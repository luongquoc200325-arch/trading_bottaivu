#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
paper_trading_server.py  v4
- Background thread fetch giá Binance mỗi 3s (server-side)
- Client poll /api/prices mỗi 3s + thử WS Binance
- AUTO SL/TP: monitor thread tự động đóng lệnh khi chạm giá
"""
import sys, io, json, threading, time, os
from datetime import datetime
from http.server import HTTPServer, BaseHTTPRequestHandler
from urllib.parse import urlparse
import requests
from dotenv import load_dotenv

load_dotenv()  # đọc .env nếu có

# market_scan.py ở cùng thư mục
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

# Safe stdout (không crash khi pipe đóng trong background thread)
try:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
except Exception:
    pass

def safe_print(*args, **kwargs):
    """Print an toàn trong background thread — im lặng khi stdout đã đóng."""
    try:
        print(*args, **kwargs)
    except (ValueError, OSError, AttributeError):
        pass

PORT           = 8080
POSITIONS_FILE = "positions.json"
TG_TOKEN       = os.getenv("TELEGRAM_BOT_TOKEN", "")
TG_CHAT        = os.getenv("TELEGRAM_CHAT_ID", "")
FAPI           = "https://fapi.binance.com/fapi/v1"

# ── Trading constants (env override) ────────────────────────────────
RISK_PCT       = float(os.getenv("RISK_PCT",       "0.01"))   # 1% mỗi lệnh
LEVERAGE       = int(os.getenv(  "LEVERAGE",       "10"))
MAX_POSITIONS  = int(os.getenv(  "MAX_POSITIONS",  "4"))
SCAN_INTERVAL  = int(os.getenv(  "SCAN_INTERVAL_HOURS", "2")) * 3600
MIN_CAPITAL    = float(os.getenv("MIN_CAPITAL",    "200"))
MAX_SL_PCT          = float(os.getenv("MAX_SL_PCT",          "5.0"))   # bỏ qua nếu SL quá rộng
MIN_SL_PCT          = float(os.getenv("MIN_SL_PCT",          "1.5"))   # sàn SL tối thiểu
MAX_MARGIN_PCT      = float(os.getenv("MAX_MARGIN_PCT",      "0.10"))  # tối đa 10% capital/lệnh
MAX_TOTAL_MARGIN_PCT= float(os.getenv("MAX_TOTAL_MARGIN_PCT","0.40"))  # tối đa 40% capital tổng cộng

# ── Shared price cache (thread-safe) ─────────────────────────────────────────
_prices: dict[str, float] = {}
_prices_lock = threading.Lock()
_prices_time: dict[str, str] = {}

def get_cached_prices() -> dict:
    with _prices_lock:
        return dict(_prices)

def set_price(symbol: str, price: float):
    with _prices_lock:
        _prices[symbol] = price
        _prices_time[symbol] = datetime.now().strftime("%H:%M:%S")

# ── Background price fetcher ──────────────────────────────────────────────────
def price_fetcher():
    """Fetch giá tất cả symbols mỗi 3 giây — chạy background."""
    while True:
        try:
            data = load_data()
            syms = [p["symbol"] for p in data["positions"] if p["status"] == "OPEN"]
            if syms:
                # Batch fetch tất cả tickers
                r = requests.get(f"{FAPI}/ticker/price", timeout=8)
                if r.status_code == 200:
                    tickers = r.json()  # list of {symbol, price}
                    sym_set = set(syms)
                    for t in tickers:
                        if t["symbol"] in sym_set:
                            set_price(t["symbol"], float(t["price"]))
        except Exception as e:
            pass  # im lang, thu lai sau 3s
        time.sleep(3)

# ── Data lock (thread-safe file access) ─────────────────────────────────────
_data_lock = threading.Lock()

# ── Data helpers ──────────────────────────────────────────────────────────────
def load_data():
    with open(POSITIONS_FILE) as f:
        return json.load(f)

def save_data(d):
    with open(POSITIONS_FILE, "w") as f:
        json.dump(d, f, indent=2, default=str)

def close_position(pos_id: int, close_price: float, result: str) -> dict | None:
    """Đóng vị thế theo ID. Thread-safe. Cộng PnL vào capital ngay."""
    with _data_lock:
        data = load_data()
        for p in data["positions"]:
            if p["id"] != pos_id or p["status"] != "OPEN":
                continue
            pnl, pp = calc_pnl(p, close_price)
            p.update({
                "status":      "CLOSED",
                "close_price": close_price,
                "close_time":  datetime.now().isoformat(),
                "pnl":         pnl,
                "result":      result,
            })

            # ── Cộng PnL thẳng vào capital ──────────────────────────────
            old_cap = data["capital"]
            data["capital"] = round(old_cap + pnl, 2)
            data["realized_pnl"] = round(
                data.get("realized_pnl", 0) + pnl, 2
            )
            # ─────────────────────────────────────────────────────────────

            data.setdefault("history", []).append(dict(p))
            save_data(data)

            icon      = "🟢" if pnl >= 0 else "🔴"
            side_icon = "📈" if p["side"] == "LONG" else "📉"
            tag       = "✅ TAKE PROFIT" if result == "TP" else "🛑 STOP LOSS" if result == "SL" else "🤚 Manual"
            tg_send(
                f"{icon} <b>{tag}</b>  {side_icon} {p['side']}\n"
                f"📊 <b>{p['symbol']}</b>\n"
                f"Entry  : {fmt_p(p['entry'])}\n"
                f"Close  : {fmt_p(close_price)}\n"
                f"PnL    : <b>${pnl:+.2f}  ({pp:+.1f}%)</b>\n"
                f"Margin : ${p['margin']}  |  Notional: ${p['margin']*p['leverage']:,}\n"
                f"Capital: ${old_cap:,.2f} → <b>${data['capital']:,.2f}</b>"
            )
            safe_print(f"[AUTO] {result} {p['symbol']} @ {close_price:.6g}  "
                  f"PnL=${pnl:+.2f}  Capital: ${old_cap} → ${data['capital']}")
            return p
        return None

# ── SL/TP auto-monitor ────────────────────────────────────────────────────────
def sl_tp_monitor():
    """Check SL/TP mỗi 3s và tự động đóng lệnh khi chạm giá."""
    safe_print("✅ SL/TP monitor thread started")
    while True:
        time.sleep(3)
        try:
            prices = get_cached_prices()
            if not prices:
                continue
            data   = load_data()
            for p in data["positions"]:
                if p["status"] != "OPEN":
                    continue
                cur = prices.get(p["symbol"])
                if cur is None:
                    continue
                hit = None
                if p["side"] == "SHORT":
                    if cur >= p["sl"]:   hit = "SL"
                    elif cur <= p["tp"]: hit = "TP"
                else:  # LONG
                    if cur <= p["sl"]:   hit = "SL"
                    elif cur >= p["tp"]: hit = "TP"
                if hit:
                    close_position(p["id"], cur, hit)
        except Exception as e:
            pass  # im lặng, thử lại sau 3s

def fmt_p(p):
    if p is None: return "—"
    if p >= 1000: return f"{p:,.2f}"
    if p >= 1:    return f"{p:.4f}"
    if p >= 0.01: return f"{p:.5f}"
    return f"{p:.7f}"

def tg_send(text):
    try:
        requests.post(f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
            json={"chat_id": TG_CHAT, "text": text, "parse_mode": "HTML"}, timeout=8)
    except: pass

def calc_pnl(pos, cur):
    if cur is None: return 0.0, 0.0
    notional = pos["margin"] * pos["leverage"]
    qty = notional / pos["entry"]
    pnl = (cur - pos["entry"]) * qty if pos["side"] == "LONG" else (pos["entry"] - cur) * qty
    return round(pnl, 2), round(pnl / pos["margin"] * 100, 2)

# ── Render HTML ───────────────────────────────────────────────────────────────
def render_dashboard():
    data          = load_data()
    cap_init      = data.get("capital_initial", 2000)  # vốn ban đầu cố định
    cap           = data["capital"]                    # vốn hiện tại (sau realized PnL)
    realized_pnl  = data.get("realized_pnl", 0)
    open_p        = [p for p in data["positions"] if p["status"] == "OPEN"]
    hist          = data.get("history", [])

    prices     = get_cached_prices()
    total_pnl  = 0.0
    used_margin = sum(p["margin"] for p in open_p)

    rows = ""
    for p in open_p:
        cur = prices.get(p["symbol"])
        pnl, pp = calc_pnl(p, cur)
        total_pnl += pnl
        sl_d = abs(p["sl"] - p["entry"]) / p["entry"] * 100
        tp_d = abs(p["tp"] - p["entry"]) / p["entry"] * 100
        side_cls = "long" if p["side"] == "LONG" else "short"
        pnl_cls  = "profit" if pnl >= 0 else "loss"

        # SL/TP alert
        alert = ""
        if cur:
            if p["side"] == "SHORT":
                if cur >= p["sl"]:  alert = '<span class="hit-sl">🔴 SL HIT</span>'
                elif cur <= p["tp"]: alert = '<span class="hit-tp">🟢 TP HIT</span>'
            else:
                if cur <= p["sl"]:  alert = '<span class="hit-sl">🔴 SL HIT</span>'
                elif cur >= p["tp"]: alert = '<span class="hit-tp">🟢 TP HIT</span>'

        age = round((datetime.now() - datetime.fromisoformat(p["open_time"])).total_seconds() / 3600, 1)

        rows += f"""<tr id="row-{p['id']}">
          <td><span class="badge {side_cls}">{p['side']}</span></td>
          <td class="sym">{p['symbol']}</td>
          <td class="mono">{fmt_p(p['entry'])}</td>
          <td class="mono price-cell" id="cp-{p['id']}" data-prev="{cur or 0}">{fmt_p(cur)}</td>
          <td><span class="sl">{fmt_p(p['sl'])}</span><br><small>-{sl_d:.1f}%</small></td>
          <td><span class="tp">{fmt_p(p['tp'])}</span><br><small>+{tp_d:.1f}%</small></td>
          <td class="mono">${p['margin']}</td>
          <td class="mono b">${p['margin']*p['leverage']:,}</td>
          <td class="mono {pnl_cls}" id="pnl-{p['id']}">{'+' if pnl>=0 else ''}{pnl:.2f}</td>
          <td class="mono {pnl_cls}" id="pp-{p['id']}">{pp:+.1f}%</td>
          <td>{alert or '⏳'}</td>
          <td><button class="btn-x" onclick="closePos({p['id']},'{p['symbol']}')">✕</button></td>
        </tr>"""

    equity     = cap + total_pnl   # cap đã bao gồm realized, + unrealized
    total_ret  = equity - cap_init  # tổng return so với vốn gốc
    r_cls      = "profit" if realized_pnl >= 0 else "loss"
    pcls       = "profit" if total_pnl >= 0 else "loss"
    eq_cls     = "g" if equity >= cap_init else "r"

    # history
    hrows = ""
    for h in reversed(hist[-10:]):
        hcls = "profit" if h.get("pnl", 0) >= 0 else "loss"
        hrows += f"""<tr>
          <td>{str(h.get('close_time',''))[:16]}</td>
          <td><b>{h.get('symbol','')}</b></td>
          <td><span class="badge {'long' if h.get('side')=='LONG' else 'short'}">{h.get('side','')}</span></td>
          <td class="mono">{fmt_p(h.get('entry'))}</td>
          <td class="mono">{fmt_p(h.get('close_price'))}</td>
          <td class="mono {hcls}">${h.get('pnl',0):+.2f}</td>
          <td>{h.get('result','—')}</td>
        </tr>"""

    pos_js = json.dumps([{
        "id": p["id"], "symbol": p["symbol"], "side": p["side"],
        "entry": p["entry"], "margin": p["margin"], "leverage": p["leverage"],
        "sl": p["sl"], "tp": p["tp"],
    } for p in open_p])

    ws_streams = "/".join(p["symbol"].lower() + "@markPrice" for p in open_p)

    return f"""<!DOCTYPE html>
<html lang="vi">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>📊 Paper Trading</title>
<link href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;600&display=swap" rel="stylesheet">
<style>
*{{box-sizing:border-box;margin:0;padding:0}}
body{{background:#070b15;color:#dde3f0;font-family:Inter,sans-serif;min-height:100vh}}
.header{{background:#0c1424;padding:16px 28px;border-bottom:1px solid #1c2d48;display:flex;align-items:center;justify-content:space-between;position:sticky;top:0;z-index:99}}
.logo{{font-size:18px;font-weight:700;background:linear-gradient(90deg,#00cfff,#7c3aed);-webkit-background-clip:text;-webkit-text-fill-color:transparent}}
.status-bar{{display:flex;align-items:center;gap:16px;font-size:12px;color:#64748b}}
.dot{{width:7px;height:7px;border-radius:50%;background:#334155}}
.dot.ok{{background:#22c55e;box-shadow:0 0 6px #22c55e88;animation:pulse 2s infinite}}
.dot.warn{{background:#f59e0b}}
.dot.err{{background:#ef4444}}
@keyframes pulse{{50%{{opacity:.4}}}}
.cards{{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;padding:20px 28px}}
.card{{background:#0f1927;border:1px solid #1c2d48;border-radius:12px;padding:16px}}
.cl{{color:#64748b;font-size:11px;text-transform:uppercase;letter-spacing:.08em;margin-bottom:4px}}
.cv{{font-size:22px;font-weight:700;font-family:'JetBrains Mono',monospace}}
.cv.g{{color:#22c55e}} .cv.r{{color:#ef4444}} .cv.y{{color:#f59e0b}} .cv.b{{color:#60a5fa}}
.sec{{padding:0 28px 24px}}
.sec-hd{{display:flex;justify-content:space-between;align-items:center;margin-bottom:12px}}
.sec-title{{font-size:11px;font-weight:600;color:#94a3b8;text-transform:uppercase;letter-spacing:.1em}}
.btn-scan{{background:linear-gradient(135deg,#7c3aed,#2563eb);color:#fff;border:none;padding:8px 16px;border-radius:7px;cursor:pointer;font-size:12px;font-weight:600}}
table{{width:100%;border-collapse:collapse;background:#0f1927;border-radius:12px;overflow:hidden;border:1px solid #1c2d48}}
th{{background:#0a1120;color:#64748b;font-size:10px;text-transform:uppercase;letter-spacing:.07em;padding:11px 13px;text-align:left;font-weight:600}}
td{{padding:13px 13px;border-bottom:1px solid #192540;font-size:12px;vertical-align:middle}}
tr:last-child td{{border-bottom:none}}
tr:hover td{{background:#111f35}}
.badge{{display:inline-block;padding:2px 9px;border-radius:20px;font-size:10px;font-weight:700}}
.badge.long{{background:rgba(34,197,94,.15);color:#22c55e;border:1px solid rgba(34,197,94,.3)}}
.badge.short{{background:rgba(239,68,68,.15);color:#ef4444;border:1px solid rgba(239,68,68,.3)}}
.sym{{font-weight:700;font-size:13px;color:#f1f5f9}}
.mono{{font-family:'JetBrains Mono',monospace}}
.profit{{color:#22c55e;font-weight:600}} .loss{{color:#ef4444;font-weight:600}}
.price-cell{{font-size:13px;font-weight:600;transition:background .2s,color .2s}}
.flash-up{{background:rgba(34,197,94,.2)!important;color:#22c55e!important}}
.flash-dn{{background:rgba(239,68,68,.2)!important;color:#ef4444!important}}
.sl{{color:#ef4444;font-size:11px;font-family:'JetBrains Mono',monospace}}
.tp{{color:#22c55e;font-size:11px;font-family:'JetBrains Mono',monospace}}
small{{color:#64748b;font-size:10px}}
.hit-sl{{display:inline-block;padding:3px 8px;background:rgba(239,68,68,.15);color:#ef4444;border:1px solid #ef4444;border-radius:5px;font-size:10px;font-weight:700;animation:blink 1s infinite}}
.hit-tp{{display:inline-block;padding:3px 8px;background:rgba(34,197,94,.15);color:#22c55e;border:1px solid #22c55e;border-radius:5px;font-size:10px;font-weight:700;animation:blink 1s infinite}}
@keyframes blink{{50%{{opacity:.3}}}}
.btn-x{{background:rgba(239,68,68,.1);border:1px solid rgba(239,68,68,.3);color:#ef4444;padding:4px 10px;border-radius:5px;cursor:pointer;font-size:11px}}
.btn-x:hover{{background:rgba(239,68,68,.25)}}
.empty{{color:#475569;padding:32px;text-align:center}}
::-webkit-scrollbar{{width:5px}} ::-webkit-scrollbar-track{{background:#070b15}} ::-webkit-scrollbar-thumb{{background:#1c2d48;border-radius:3px}}
</style>
</head>
<body>
<div class="header">
  <div class="logo">📊 Paper Trading</div>
  <div class="status-bar">
    <div class="dot" id="dot"></div>
    <span id="src">Đang kết nối...</span>
    <span>|</span>
    <span id="tick">—</span>
    <span>|</span>
    <span style="color:#334155">REST fallback: 3s</span>
  </div>
</div>

<div class="cards">
  <div class="card"><div class="cl">Vốn Gốc</div><div class="cv y">${cap_init:,}</div></div>
  <div class="card"><div class="cl">Capital Hiện Tại</div><div class="cv {'g' if cap>=cap_init else 'r'}">${cap:,.2f}</div></div>
  <div class="card"><div class="cl">Realized PnL</div><div class="cv {r_cls}">${realized_pnl:+.2f}</div></div>
  <div class="card"><div class="cl">Unrealized PnL</div><div class="cv {pcls}" id="upnl">${total_pnl:+.2f}</div></div>
  <div class="card"><div class="cl">Total Equity</div><div class="cv {eq_cls}" id="equity">${equity:,.2f}</div></div>
  <div class="card"><div class="cl">Total Return</div><div class="cv {eq_cls}" id="upnlpct">{total_ret/cap_init*100:+.2f}%</div></div>
  <div class="card"><div class="cl">Margin Dùng</div><div class="cv b">${used_margin} / ${cap:,.0f}</div></div>
  <div class="card"><div class="cl">Open / Closed</div><div class="cv b">{len(open_p)} / {len(hist)}</div></div>
</div>

<div class="sec">
  <div class="sec-hd">
    <div class="sec-title">📈 Open Positions</div>
    <button class="btn-scan" onclick="runScan()">🔍 Scan Kèo Mới</button>
  </div>
  <table>
    <thead><tr><th>Side</th><th>Symbol</th><th>Entry</th><th>Giá Hiện Tại</th><th>SL</th><th>TP</th><th>Margin</th><th>Notional</th><th>PnL $</th><th>PnL %</th><th>Alert</th><th></th></tr></thead>
    <tbody>{rows or '<tr><td colspan="12" class="empty">Chưa có vị thế</td></tr>'}</tbody>
  </table>
</div>

<div class="sec">
  <div class="sec-hd"><div class="sec-title">📋 Lịch Sử ({len(hist)} trades)</div></div>
  <table>
    <thead><tr><th>Thời gian</th><th>Symbol</th><th>Side</th><th>Entry</th><th>Close</th><th>PnL</th><th>Result</th></tr></thead>
    <tbody>{hrows or '<tr><td colspan="7" class="empty">Chưa có</td></tr>'}</tbody>
  </table>
</div>

<script>
const POSITIONS = {pos_js};
const CAPITAL   = {cap};
const prices    = {{}};
const dot       = document.getElementById('dot');
const srcEl     = document.getElementById('src');

// ── Helper format price ────────────────────────────────────────────────────
function fmtP(p) {{
  if (!p && p !== 0) return '—';
  if (p >= 1000) return p.toLocaleString('en', {{minimumFractionDigits:2,maximumFractionDigits:2}});
  if (p >= 1)    return p.toFixed(4);
  if (p >= 0.01) return p.toFixed(5);
  return p.toFixed(7);
}}

// ── Update a single price cell ─────────────────────────────────────────────
function applyPrice(symbol, price) {{
  POSITIONS.forEach(p => {{
    if (p.symbol !== symbol) return;
    const cell = document.getElementById('cp-' + p.id);
    if (!cell) return;
    const prev = parseFloat(cell.dataset.prev || 0);
    cell.textContent = fmtP(price);
    cell.dataset.prev = price;
    if (prev && price > prev) {{ cell.classList.add('flash-up'); setTimeout(()=>cell.classList.remove('flash-up'), 400); }}
    if (prev && price < prev) {{ cell.classList.add('flash-dn'); setTimeout(()=>cell.classList.remove('flash-dn'), 400); }}
    prices[symbol] = price;
    updatePnL(p);
  }});
  recalcTotal();
  document.getElementById('tick').textContent = new Date().toLocaleTimeString('vi-VN');
}}

// ── PnL per position ───────────────────────────────────────────────────────
function updatePnL(p) {{
  const cur = prices[p.symbol];
  if (!cur) return;
  const notional = p.margin * p.leverage;
  const qty      = notional / p.entry;
  const pnl      = p.side === 'LONG' ? (cur - p.entry)*qty : (p.entry - cur)*qty;
  const pp       = pnl / p.margin * 100;
  const cls      = pnl >= 0 ? 'profit mono' : 'loss mono';
  const pe = document.getElementById('pnl-' + p.id);
  const ppe= document.getElementById('pp-'  + p.id);
  if (pe)  {{ pe.textContent  = (pnl>=0?'+':'') + pnl.toFixed(2); pe.className  = cls; }}
  if (ppe) {{ ppe.textContent = (pp >=0?'+':'') + pp.toFixed(1)+'%'; ppe.className = cls; }}
  // SL/TP alert
  const alertEl = document.querySelector('#row-' + p.id + ' td:nth-child(10)');
  if (alertEl) {{
    let a = '⏳';
    if      (p.side==='SHORT' && cur>=p.sl)  a = '<span class="hit-sl">🔴 SL HIT</span>';
    else if (p.side==='SHORT' && cur<=p.tp)  a = '<span class="hit-tp">🟢 TP HIT</span>';
    else if (p.side==='LONG'  && cur<=p.sl)  a = '<span class="hit-sl">🔴 SL HIT</span>';
    else if (p.side==='LONG'  && cur>=p.tp)  a = '<span class="hit-tp">🟢 TP HIT</span>';
    alertEl.innerHTML = a;
  }}
}}

// ── Total PnL card ─────────────────────────────────────────────────────────
function recalcTotal() {{
  let total = 0;
  POSITIONS.forEach(p => {{
    const cur = prices[p.symbol];
    if (!cur) return;
    const n = p.margin * p.leverage / p.entry;
    total += p.side==='LONG' ? (cur-p.entry)*n : (p.entry-cur)*n;
  }});
  const eq  = CAPITAL + total;
  const cls = total >= 0 ? 'cv g' : 'cv r';
  const eqEl  = document.getElementById('equity');
  const pnlEl = document.getElementById('upnl');
  const pctEl = document.getElementById('upnlpct');
  if (eqEl)  {{ eqEl.textContent  = '$' + eq.toFixed(2); eqEl.className = cls; }}
  if (pnlEl) {{ pnlEl.textContent = (total>=0?'+':'') + '$' + Math.abs(total).toFixed(2); pnlEl.className = cls; }}
  if (pctEl) {{ pctEl.textContent = (total/CAPITAL*100).toFixed(2)+'%'; pctEl.className = cls; }}
}}

// ── REST poll từ SERVER (luôn hoạt động) ──────────────────────────────────
function fetchREST() {{
  fetch('/api/prices')
    .then(r => r.json())
    .then(data => {{
      Object.entries(data).forEach(([sym, price]) => applyPrice(sym, price));
    }})
    .catch(() => {{}});
}}
fetchREST();                       // ngay lập tức khi load
setInterval(fetchREST, 3000);      // mỗi 3 giây

// ── Binance WebSocket (optional enhancement) ───────────────────────────────
const WS_STREAMS = "{ws_streams}";
let ws;
function connectWS() {{
  if (!WS_STREAMS) return;
  try {{
    ws = new WebSocket('wss://fstream.binance.com/stream?streams=' + WS_STREAMS);
    ws.onopen  = () => {{ dot.className='dot ok'; srcEl.textContent='🟢 Binance WS (realtime)'; }};
    ws.onmessage = e => {{
      const d = JSON.parse(e.data).data;
      if (d && d.s && d.p) applyPrice(d.s, parseFloat(d.p));
    }};
    ws.onerror = ws.onclose = () => {{
      dot.className = 'dot warn';
      srcEl.textContent = '🟡 REST 3s (WS off)';
    }};
  }} catch(e) {{
    dot.className = 'dot warn';
    srcEl.textContent = '🟡 REST 3s only';
  }}
}}
setTimeout(connectWS, 500);   // thử WS sau 500ms (REST đã chạy trước)

// ── Actions ───────────────────────────────────────────────────────────────
function closePos(id, sym) {{
  if (!confirm('Đóng ' + sym + '?')) return;
  fetch('/api/close/'+id, {{method:'POST'}}).then(r=>r.json())
    .then(d=>{{ alert(d.message); location.reload(); }});
}}
function runScan() {{
  if (!confirm('Scan full market và gửi Telegram?')) return;
  fetch('/api/scan', {{method:'POST'}}).then(r=>r.json()).then(d=>alert(d.message));
}}
</script>
</body>
</html>"""

# ── Auto-trade engine ──────────────────────────────────────────────────────
def auto_trade(signals: list) -> list:
    """
    Mở vị thế tự động từ danh sách signals.
    - Tối đa MAX_POSITIONS, không trung symbol
    - Sizing: 2% risk / SL% = notional
    - Trả về list positions đã mở
    """
    if not signals:
        return []

    with _data_lock:
        data        = load_data()
        cap         = data["capital"]
        open_syms   = {p["symbol"] for p in data["positions"] if p["status"] == "OPEN"}
        open_count  = len(open_syms)
        slots       = MAX_POSITIONS - open_count
        next_id     = max((p["id"] for p in data["positions"]), default=0) + 1

        if slots <= 0:
            safe_print(f"[AUTO] Đã đủ {MAX_POSITIONS} positions, bỏ qua scan")
            return []
        if cap < MIN_CAPITAL:
            safe_print(f"[AUTO] Capital ${cap} < ${MIN_CAPITAL}, không vào lệnh")
            return []

        new_positions = []
        # Lấy tối đa 2 SHORT + 2 LONG để tánh all-in 1 hướng
        short_taken = sum(1 for p in data["positions"] if p["status"]=="OPEN" and p["side"]=="SHORT")
        long_taken  = sum(1 for p in data["positions"] if p["status"]=="OPEN" and p["side"]=="LONG")

        for sig in signals:
            if len(new_positions) >= slots:
                break
            sym  = sig["symbol"]
            side = sig["side"]
            if sym in open_syms:
                continue  # đã có vị thế rồi
            sl_pct_raw = sig.get("sl_pct") or 2.0
            # Áp sàn SL tối thiểu — tránh notional khổng lồ khi ATR nhỏ
            if sl_pct_raw < MIN_SL_PCT:
                safe_print(f"[AUTO] {sym} SL={sl_pct_raw:.2f}% quá hẹp → nâng lên {MIN_SL_PCT}%")
                sl_pct_raw = MIN_SL_PCT
            if sl_pct_raw > MAX_SL_PCT:
                safe_print(f"[AUTO] {sym} SL={sl_pct_raw:.1f}% quá rộng, bỏ")
                continue
            # giới hạn 2 cùng chiều
            if side == "SHORT" and short_taken >= 2:
                continue
            if side == "LONG"  and long_taken  >= 2:
                continue

            # Lấy giá thực tế hiện tại
            cur = get_cached_prices().get(sym)
            if not cur:
                try:
                    r   = requests.get(f"{FAPI}/ticker/price", params={"symbol":sym}, timeout=5)
                    cur = float(r.json()["price"])
                    set_price(sym, cur)
                except:
                    safe_print(f"[AUTO] {sym} không lấy được giá, bỏ")
                    continue

            # ── Kiểm tra tổng margin đang dùng ──────────────────────────────────
            used_margin = sum(
                p["margin"] for p in data["positions"]
                if p["status"] == "OPEN"
            ) + sum(p["margin"] for p in new_positions)
            max_total   = cap * MAX_TOTAL_MARGIN_PCT
            if used_margin >= max_total:
                safe_print(f"[AUTO] Tổng margin ${used_margin:.0f} ≥ giới hạn ${max_total:.0f} (40% capital), dừng")
                break

            # ── Sizing: 2 trần cứng ───────────────────────────────────────────
            risk_usd         = cap * RISK_PCT              # VD $19.5
            margin_from_risk = risk_usd / (sl_pct_raw / 100) / LEVERAGE
            margin_cap       = cap * MAX_MARGIN_PCT         # VD $200
            remaining_cap    = max_total - used_margin      # slot còn lại

            margin = min(margin_from_risk, margin_cap, remaining_cap)
            margin = max(10, round(margin))                 # tối thiểu $10
            notional = margin * LEVERAGE

            safe_print(
                f"[SIZING] {sym}  SL={sl_pct_raw:.2f}%"
                f"  risk_margin=${margin_from_risk:.0f}"
                f"  cap_margin=${margin_cap:.0f}"
                f"  → margin=${margin}  notional=${notional:,}"
            )

            # SL / TP
            sl_pct = sl_pct_raw / 100
            tp_pct = sl_pct * 3  # RR 3:1
            if side == "SHORT":
                sl = round(cur * (1 + sl_pct), 8)
                tp = round(cur * (1 - tp_pct), 8)
            else:
                sl = round(cur * (1 - sl_pct), 8)
                tp = round(cur * (1 + tp_pct), 8)

            pos = {
                "id":        next_id,
                "symbol":    sym,
                "side":      side,
                "entry":     cur,
                "margin":    margin,
                "leverage":  LEVERAGE,
                "sl":        sl,
                "tp":        tp,
                "status":    "OPEN",
                "open_time": datetime.now().isoformat(),
                "pnl":       0,
                "note":      f"Auto {datetime.now().strftime('%H:%M')} | BB={sig.get('bb_pos',0):.0f}% | RSI={sig.get('rsi',0):.0f} | Vol=${sig.get('vol_m',0):.0f}M | Score={sig.get('score',0):.0f}",
            }
            data["positions"].append(pos)
            new_positions.append(pos)
            open_syms.add(sym)
            next_id += 1
            if side == "SHORT": short_taken += 1
            else:               long_taken  += 1
            safe_print(f"[AUTO] Open {side} {sym} @ {cur}  margin=${margin}  SL={sl_pct_raw:.1f}%")

        if new_positions:
            save_data(data)
            # Telegram notification
            ts  = datetime.now().strftime("%H:%M %d/%m")
            msg = f"🤖 <b>AUTO TRADE — {len(new_positions)} lệnh mới</b>  🕐 {ts}\n"
            msg += f"💼 Capital: ${cap:,.2f}  |  Risk/lệnh: ${cap*RISK_PCT:.0f}\n"
            msg += "━━━━━━━━━━━━━━━━━━━━━━━━\n"
            for pos in new_positions:
                icon  = "🟢" if pos["side"]=="LONG" else "🔴"
                sl_d  = abs(pos["sl"]-pos["entry"])/pos["entry"]*100
                tp_d  = abs(pos["tp"]-pos["entry"])/pos["entry"]*100
                msg  += (
                    f"{icon} <b>{pos['symbol']}</b>  {pos['side']}\n"
                    f"   Entry: {fmt_p(pos['entry'])}\n"
                    f"   SL: -{sl_d:.1f}%  →  TP: +{tp_d:.1f}%  (RR 3:1)\n"
                    f"   Margin: ${pos['margin']}  |  Notional: ${pos['margin']*LEVERAGE:,}\n"
                )
            tg_send(msg)

        return new_positions


# ── Scheduled scan every 2h ────────────────────────────────────────────
_next_scan_time: float = 0.0

def scheduled_scan_and_trade():
    global _next_scan_time
    safe_print("✅ Auto scan thread started (mỗi 2h)")
    # Chạy lần đầu sau 30 giây (cho phép server khởi động)
    time.sleep(30)
    while True:
        _next_scan_time = time.time() + SCAN_INTERVAL
        ts = datetime.now().strftime("%H:%M %d/%m")
        safe_print(f"[SCAN] Bắt đầu scan tự động... {ts}")
        tg_send(f"🔍 <b>AUTO SCAN</b>  🕐 {ts}\nĐang quét Binance Futures (vol ≥ $30M)...")
        try:
            from market_scan import scan_for_signals
            result  = scan_for_signals(min_vol=30, tf="1h", verbose=False)
            signals = result["signals"]
            safe_print(f"[SCAN] Tìm được {len(signals)} tín hiệu, quét {result['total_scanned']} pairs")

            if signals:
                opened = auto_trade(signals)
                if not opened:
                    tg_send(
                        f"ℹ️ <b>Auto Scan xong</b>  {ts}\n"
                        f"Tín hiệu: {len(signals)} | Không mở thêm "
                        f"(dủ {MAX_POSITIONS} positions hoặc bị lọc)"
                    )
            else:
                tg_send(f"ℹ️ Scan xong {ts}: Không có tín hiệu rõ ràng.")
        except Exception as e:
            safe_print(f"[SCAN ERROR] {e}")
            tg_send(f"⚠️ Scan lỗi: {e}")

        # Ngủ đến scan tiếp theo
        sleep_sec = max(60, _next_scan_time - time.time())
        next_dt   = datetime.fromtimestamp(_next_scan_time).strftime("%H:%M")
        safe_print(f"[SCAN] Scan tiếp theo lúc {next_dt} (ngủ {sleep_sec/3600:.1f}h)")
        time.sleep(sleep_sec)


# ── HTTP Handler ──────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a): pass

    def do_GET(self):
        path = urlparse(self.path).path
        if path == "/":
            html = render_dashboard().encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            self.wfile.write(html)

        elif path == "/api/prices":
            p = get_cached_prices()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()
            self.wfile.write(json.dumps(p).encode())

        elif path == "/api/positions":
            data = load_data()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(data).encode())

        else:
            self.send_response(404); self.end_headers()

    def do_POST(self):
        path = urlparse(self.path).path

        if path.startswith("/api/close/"):
            pos_id = int(path.split("/")[-1])
            cur    = get_cached_prices().get("")
            # get current price first
            data_tmp = load_data()
            sym = next((p["symbol"] for p in data_tmp["positions"] if p["id"]==pos_id), None)
            if sym:
                cur = get_cached_prices().get(sym)
                if not cur:
                    try:
                        r   = requests.get(f"{FAPI}/ticker/price", params={"symbol":sym}, timeout=5)
                        cur = float(r.json()["price"])
                    except: cur = None
            closed = close_position(pos_id, cur, "Manual") if cur else None
            if closed:
                self._json({"ok":True,"message":f"{sym} đóng tại {fmt_p(cur)} | PnL ${closed['pnl']:+.2f}"})
            else:
                self._json({"ok":False,"message":"Không tìm thấy vị thế hoặc không lấy được giá"})

        elif path == "/api/scan":
            def bg():
                try:
                    from market_scan import scan_for_signals
                    result  = scan_for_signals(min_vol=30, tf="1h")
                    signals = result["signals"]
                    if signals:
                        auto_trade(signals)
                    else:
                        tg_send(f"ℹ️ Scan xong: không có tín hiệu rõ ràng.")
                except Exception as e:
                    tg_send(f"⚠️ Scan lỗi: {e}")
            threading.Thread(target=bg, daemon=True).start()
            next_ts = datetime.fromtimestamp(_next_scan_time).strftime("%H:%M") if _next_scan_time else "?"
            self._json({"ok":True,"message":f"Scan bắt đầu... kết quả gửi Telegram 📲 | Auto scan tiếp theo: {next_ts}"})  

        else:
            self.send_response(404); self.end_headers()

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.end_headers()
        self.wfile.write(body)

# ── Startup ───────────────────────────────────────────────────────────────────
def push_trades():
    data   = load_data()
    open_p = [p for p in data["positions"] if p["status"] == "OPEN"]
    if not open_p: return
    msg = f"🚀 <b>PAPER TRADING — {len(open_p)} lệnh đang mở</b>\n💼 $2,000 | x10 | dashboard: localhost:{PORT}\n━━━━━━━━━━━━━━━━━━━━━━\n"
    for p in open_p:
        icon = "🟢" if p["side"]=="LONG" else "🔴"
        sl_d = abs(p['sl']-p['entry'])/p['entry']*100
        tp_d = abs(p['tp']-p['entry'])/p['entry']*100
        msg += f"{icon} <b>{p['symbol']}</b> {p['side']} @ {fmt_p(p['entry'])}\n   SL -{sl_d:.1f}% → TP +{tp_d:.1f}%\n   {p.get('note','')}\n\n"
    tg_send(msg)
    safe_print(f"✅ Pushed {len(open_p)} trades → @ttestinbg")

if __name__ == "__main__":
    safe_print(f"\n{'='*55}")
    safe_print(f"  📊 PAPER TRADING SERVER v5")
    safe_print(f"  🌐 http://localhost:{PORT}")
    safe_print(f"  📡 Giá: Server REST 3s + Binance WS")
    safe_print(f"  🤖 Auto SL/TP: ON  |  Auto Scan: mỗi 2h")
    safe_print(f"{'='*55}")

    push_trades()

    # Start background threads
    threading.Thread(target=price_fetcher,          daemon=True).start()
    print("✅ Price fetcher started")
    time.sleep(1)
    threading.Thread(target=sl_tp_monitor,          daemon=True).start()
    threading.Thread(target=scheduled_scan_and_trade, daemon=True).start()

    server = HTTPServer(("localhost", PORT), Handler)
    print(f"✅ Server: http://localhost:{PORT}  (Ctrl+C để dừng)\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer dừng.")
