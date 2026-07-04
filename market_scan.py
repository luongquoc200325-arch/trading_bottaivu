#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
market_scan.py  -  Scan full Binance Futures market, filter vol > 30M$
Tim tin hieu Pin Bar @ Bollinger Band tren 1h, gui ket qua vao Telegram.

Chay TU MAY LOCAL (Binance bi block tren server AWS).

Usage:
    python market_scan.py
    python market_scan.py --min-vol 50    # Vol > 50M$
    python market_scan.py --tf 4h         # Khung 4h
    python market_scan.py --dry-run       # In ra, khong gui TG
    python market_scan.py --signals-only  # Chi gui pairs co tin hieu
"""

import sys, io, argparse, time, os
import requests, pandas as pd, numpy as np
from datetime import datetime
from dotenv import load_dotenv

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
load_dotenv()

# ── Config ────────────────────────────────────────────────────────────────────
TELEGRAM_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "8964426583:AAFE4NCVis-mHjPKz_c6u3I-G5LG_RSGdD8")
TELEGRAM_CHAT  = os.getenv("TELEGRAM_CHAT_ID",  "-1003991873456")   # @ttestinbg

FAPI_BASE   = "https://fapi.binance.com"
TICKER_URL  = f"{FAPI_BASE}/fapi/v1/ticker/24hr"
KLINES_URL  = f"{FAPI_BASE}/fapi/v1/klines"

REQ_DELAY   = 0.22   # s giua cac request
PINBAR_MIN  = 0.5
RSI_LONG    = 45
RSI_SHORT   = 55
RR          = 3.0
BB_LEN      = 20
BB_STD      = 2.0
RSI_LEN     = 14
ATR_LEN     = 14
FEE_SLIP    = 0.14   # % tong chi phi / lenh

EXCLUDE = {"USDC","FDUSD","BUSD","DAI","TUSD","EUR","GBP"}


# ── Indicators ────────────────────────────────────────────────────────────────
def bbands(close, length=BB_LEN, std=BB_STD):
    ma = close.rolling(length).mean()
    sd = close.rolling(length).std(ddof=0)
    return ma + std * sd, ma, ma - std * sd

def calc_rsi(close, length=RSI_LEN):
    d = close.diff()
    g = d.clip(lower=0).ewm(alpha=1/length, adjust=False).mean()
    l = (-d.clip(upper=0)).ewm(alpha=1/length, adjust=False).mean()
    return 100 - 100 / (1 + g / l.replace(0, np.nan))

def calc_atr(df, length=ATR_LEN):
    hl = df["high"] - df["low"]
    hc = (df["high"] - df["close"].shift()).abs()
    lc = (df["low"]  - df["close"].shift()).abs()
    return pd.concat([hl, hc, lc], axis=1).max(axis=1).ewm(alpha=1/length, adjust=False).mean()


# ── Binance API ───────────────────────────────────────────────────────────────
def get_futures_symbols(min_vol_m: float = 30.0) -> list[dict]:
    """Lay tat ca USDT futures pairs voi vol 24h > min_vol_m trieu USD."""
    resp = requests.get(TICKER_URL, timeout=15)
    resp.raise_for_status()
    tickers = resp.json()

    results = []
    for t in tickers:
        sym = t["symbol"]
        if not sym.endswith("USDT"):
            continue
        base = sym[:-4]
        if any(base.startswith(ex) for ex in EXCLUDE):
            continue
        try:
            vol_m  = float(t["quoteVolume"]) / 1_000_000   # USDT volume
            chg24h = float(t["priceChangePercent"])
            price  = float(t["lastPrice"])
        except (ValueError, TypeError):
            continue
        if vol_m < min_vol_m:
            continue
        results.append({
            "symbol": sym,
            "price":  price,
            "chg24h": chg24h,
            "vol_m":  vol_m,
        })

    return sorted(results, key=lambda x: x["vol_m"], reverse=True)


def get_klines(symbol: str, interval: str = "1h", limit: int = 200) -> pd.DataFrame:
    params = {"symbol": symbol, "interval": interval, "limit": limit}
    for attempt in range(3):
        try:
            resp = requests.get(KLINES_URL, params=params, timeout=10)
            resp.raise_for_status()
            data = resp.json()
            if not isinstance(data, list) or not data:
                return pd.DataFrame()
            df = pd.DataFrame(data, columns=[
                "ts","open","high","low","close","volume",
                "close_time","quote_vol","trades","tbbase","tbquote","ignore"
            ])
            for c in ["open","high","low","close","volume","quote_vol"]:
                df[c] = pd.to_numeric(df[c], errors="coerce")
            df["dt"] = pd.to_datetime(df["ts"].astype("int64"), unit="ms")
            return df.set_index("dt")
        except Exception as e:
            time.sleep((attempt + 1) * 2)
    return pd.DataFrame()


# ── Strategy ──────────────────────────────────────────────────────────────────
def analyze(df: pd.DataFrame) -> dict | None:
    if len(df) < BB_LEN + RSI_LEN + 5:
        return None

    c = df["close"]
    bbu, bbm, bbl = bbands(c)
    r   = calc_rsi(c)
    at  = calc_atr(df)

    price   = float(c.iloc[-1])
    cur_bbu = float(bbu.iloc[-1])
    cur_bbm = float(bbm.iloc[-1])
    cur_bbl = float(bbl.iloc[-1])
    cur_rsi = float(r.iloc[-1])
    cur_atr = float(at.iloc[-1])
    atr_pct = cur_atr / price * 100 if price else 0
    bb_pos  = (price - cur_bbl) / (cur_bbu - cur_bbl) * 100 if cur_bbu != cur_bbl else 50
    bb_w    = (cur_bbu - cur_bbl) / cur_bbm * 100 if cur_bbm else 0

    ema50  = c.ewm(span=50, adjust=False).mean()
    trend  = "UP ↑" if price > float(ema50.iloc[-1]) else "DOWN ↓"

    # Volume spike vs 7d avg
    vol24  = float(df["quote_vol"].tail(24).sum())
    avg7d  = float(df["quote_vol"].mean()) * 24
    spike  = vol24 / avg7d if avg7d > 0 else 1

    # Signal scan (last 3 candles)
    signal = "NEUTRAL"
    sl_pct = tp_pct = None

    for i in [-1, -2, -3]:
        row = df.iloc[i]
        o, h, lo, cl = float(row["open"]), float(row["high"]), float(row["low"]), float(row["close"])
        rng = h - lo
        if rng <= 0:
            continue

        # LONG
        lower_wick = min(o, cl) - lo
        if lo <= float(bbl.iloc[i]) and lower_wick / rng >= PINBAR_MIN and cur_rsi <= RSI_LONG:
            sl   = lo * 0.998
            dist = price - sl
            if dist > 0:
                signal = "LONG"
                sl_pct = dist / price * 100
                tp_pct = sl_pct * RR
            break

        # SHORT
        upper_wick = h - max(o, cl)
        if h >= float(bbu.iloc[i]) and upper_wick / rng >= PINBAR_MIN and cur_rsi >= RSI_SHORT:
            sl   = h * 1.002
            dist = sl - price
            if dist > 0:
                signal = "SHORT"
                sl_pct = dist / price * 100
                tp_pct = sl_pct * RR
            break

    return {
        "price": price, "rsi": cur_rsi, "atr_pct": atr_pct,
        "bb_pos": bb_pos, "bb_width": bb_w, "trend": trend,
        "spike": spike, "signal": signal,
        "sl_pct": sl_pct, "tp_pct": tp_pct,
    }


# ── Telegram ──────────────────────────────────────────────────────────────────
def tg_send(text: str, chat: str = None):
    chat = chat or TELEGRAM_CHAT
    if not TELEGRAM_TOKEN or not chat:
        print(text); return
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{TELEGRAM_TOKEN}/sendMessage",
            json={"chat_id": chat, "text": text, "parse_mode": "HTML"},
            timeout=10
        )
        if not r.json().get("ok"):
            print(f"[TG WARN] {r.json()}")
    except Exception as e:
        print(f"[TG ERROR] {e}")
    time.sleep(0.3)


def fmt_p(p: float) -> str:
    if p is None: return "—"
    if p >= 1000: return f"${p:,.1f}"
    if p >= 1:    return f"${p:.4f}"
    if p >= 0.01: return f"${p:.5f}"
    return f"${p:.8f}"



# ── Core scan logic (importable) ─────────────────────────────────────────
def scan_for_signals(
    min_vol: float = 30.0,
    tf: str = "1h",
    limit: int = 200,
    verbose: bool = False,
) -> dict:
    """
    Scan Binance Futures và trả về kết quả dưới dạng dict:
    {
        'signals':  [{…signal fields…}],
        'watchlist': [{…}],
        'total_scanned': N,
        'total_pairs': M,
        'ts': '14:30 04/07',
    }
    Signal fields: symbol, side, price, vol_m, chg24h, rsi, bb_pos,
                   atr_pct, trend, sl_pct, tp_pct, score
    """
    ts    = datetime.now().strftime("%H:%M %d/%m")
    pairs = get_futures_symbols(min_vol)

    signals, watchlist, scanned = [], [], 0

    for idx, pair in enumerate(pairs, 1):
        sym = pair["symbol"]
        if verbose:
            print(f"[{idx:>3}/{len(pairs)}] {sym:<16}", end="  ", flush=True)

        df = get_klines(sym, tf, limit)
        time.sleep(REQ_DELAY)
        if df.empty:
            if verbose: print("NO DATA")
            continue

        res = analyze(df)
        if not res:
            if verbose: print("SKIP")
            continue

        scanned += 1
        sig = res["signal"]
        if verbose:
            print(f"RSI={res['rsi']:.0f}  BBpos={res['bb_pos']:.0f}%  {sig}")

        entry = {**pair, **res, "side": sig}

        if sig in ("LONG", "SHORT"):
            # Quality score: comb bb_extreme + rsi_extreme + log(vol)
            import math
            if sig == "SHORT":
                score = res["bb_pos"] + (res["rsi"] - 50) + math.log10(max(pair["vol_m"], 1)) * 10
            else:
                score = (100 - res["bb_pos"]) + (50 - res["rsi"]) + math.log10(max(pair["vol_m"], 1)) * 10
            entry["score"] = round(score, 1)
            signals.append(entry)
        elif res["bb_pos"] < 20 or res["bb_pos"] > 80:
            watchlist.append(entry)

    # Sort signals by quality score desc
    signals.sort(key=lambda x: x.get("score", 0), reverse=True)

    return {
        "signals":       signals,
        "watchlist":     watchlist,
        "total_scanned": scanned,
        "total_pairs":   len(pairs),
        "ts":            ts,
    }


# ── Main (CLI) ──────────────────────────────────────────────────────────────────────
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-vol",      type=float, default=30.0)
    ap.add_argument("--tf",           default="1h")
    ap.add_argument("--dry-run",      action="store_true")
    ap.add_argument("--signals-only", action="store_true")
    args = ap.parse_args()

    print(f"\n{'='*60}")
    print(f"  BINANCE FUTURES SCAN | TF:{args.tf} | MinVol:${args.min_vol}M")
    print(f"  {datetime.now().strftime('%H:%M %d/%m')}")
    print(f"{'='*60}\n")

    print("Scanning...")
    result = scan_for_signals(args.min_vol, args.tf, verbose=True)
    signals   = result["signals"]
    watchlist = result["watchlist"]
    ts        = result["ts"]

    def send_or_print(text):
        if args.dry_run: print(text)
        else:            tg_send(text)

    send_or_print(
        f"📡 <b>BINANCE FUTURES SCAN</b>\n"
        f"🕐 {ts}  |  TF: {args.tf}  |  Vol ≥ ${args.min_vol}M\n"
        f"📊 Quét {result['total_scanned']}/{result['total_pairs']} pairs\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━"
    )

    # Signals
    if signals:
        msg = f"🎯 <b>{len(signals)} TÍN HIỆU</b> | Binance Futures {args.tf}\n━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for r in signals:
            icon = "🟢" if r["signal"] == "LONG" else "🔴"
            sl   = f"{r['sl_pct']:.2f}%" if r.get("sl_pct") else "—"
            tp   = f"{r['tp_pct']:.2f}%" if r.get("tp_pct") else "—"
            msg += (
                f"\n{icon} <b>{r['symbol']}</b>  {r['signal']}\n"
                f"   💰 {fmt_p(r['price'])}  |  📊 Vol: ${r['vol_m']:.0f}M  |  24h: {r['chg24h']:+.1f}%\n"
                f"   RSI: {r['rsi']:.0f}  |  ATR: {r['atr_pct']:.2f}%  |  Trend: {r['trend']}\n"
                f"   SL: -{sl}  →  TP: +{tp}  (RR {RR:.0f}:1)  |  Score: {r.get('score',0):.0f}\n"
                f"   ─────────────────────────\n"
            )
        send_or_print(msg)
    else:
        send_or_print(f"ℹ️ Không có tín hiệu rõ ràng lúc {ts}.")

    # Watchlist
    if watchlist and not args.signals_only:
        wl = sorted(watchlist, key=lambda x: abs(x["bb_pos"] - 50), reverse=True)[:20]
        msg2 = f"👀 <b>WATCH LIST</b> ({len(wl)} pairs gần BB)\n━━━━━━━━━━━━━━━━━━━━━━━━\n"
        for r in wl:
            zone = "⬇️ Lower BB" if r["bb_pos"] < 20 else "⬆️ Upper BB"
            msg2 += (
                f"  • <b>{r['symbol']}</b>  {zone}\n"
                f"    RSI {r['rsi']:.0f} | ATR {r['atr_pct']:.2f}% | ${r['vol_m']:.0f}M | {r['trend']}\n"
            )
        send_or_print(msg2)

    # Summary
    summary = (
        f"\n✅ <b>SCAN HOÀN TẤT</b>\n"
        f"   📊 Đã quét: {result['total_scanned']}/{result['total_pairs']} pairs\n"
        f"   🎯 Tín hiệu: {len(signals)}\n"
        f"   👀 Watch:    {len(watchlist)}\n"
        f"   ⚙️ TF: {args.tf} | MinVol: ${args.min_vol}M\n"
        f"━━━━━━━━━━━━━━━━━━━━━━━━"
    )
    send_or_print(summary)
    print(f"\nXong! Signals={len(signals)}  Watch={len(watchlist)}")


if __name__ == "__main__":
    main()
