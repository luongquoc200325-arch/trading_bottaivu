# -*- coding: utf-8 -*-
"""
read_chart.py  -  Doc chart nhanh cho danh sach token
Hien thi: gia, BB, RSI, ATR, Trend, Volume spike, Signal forming
"""
import sys, io, requests, time
import pandas as pd
import numpy as np
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"
TICKER_URL = "https://fapi.binance.com/fapi/v1/ticker/24hr"

# ── Token aliases ──────────────────────────────────────────────
ALIASES = {
    "velvet": "VELVETUSDT", "VELVET": "VELVETUSDT",
    "labs":   "LABUSDT",    "lab":    "LABUSDT",
    "lab":    "LABUSDT",
    "beat":   "BEATUSDT",   "BEAT":   "BEATUSDT",
    "ub":     "BREVUSDT",   "UB":     "BREVUSDT",   # BREV = UB
    "brev":   "BREVUSDT",   "BREV":   "BREVUSDT",
    "birb":   "BIRBUSDT",   "BIRB":   "BIRBUSDT",
    "xrp":    "XRPUSDT",    "eth":    "ETHUSDT",
    "btc":    "BTCUSDT",    "sol":    "SOLUSDT",
    "uni":    "UNIUSDT",    "fil":    "FILUSDT",
}

def resolve(name: str) -> str:
    name = name.strip()
    alias = ALIASES.get(name.lower(), None) or ALIASES.get(name, None)
    if alias:
        return alias
    if not name.upper().endswith("USDT"):
        return name.upper() + "USDT"
    return name.upper()

def safe_get(url, params=None, timeout=12):
    try:
        r = requests.get(url, params=params, timeout=timeout)
        r.raise_for_status()
        d = r.json()
        return d if isinstance(d, (list, dict)) else None
    except Exception as e:
        return None

def fetch_candles(symbol: str, interval: str = "1h", limit: int = 200) -> pd.DataFrame:
    data = safe_get(KLINES_URL, {"symbol": symbol, "interval": interval, "limit": limit})
    if not data or not isinstance(data, list):
        return pd.DataFrame()
    df = pd.DataFrame(data, columns=[
        "ts","open","high","low","close","volume",
        "close_time","qav","n","tbbase","tbquote","ignore"])
    for c in ["open","high","low","close","volume","qav"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dt"] = pd.to_datetime(df["ts"], unit="ms")
    return df.set_index("dt")

def calc_bb(series, length=20, std_mult=2.0):
    ma  = series.rolling(length).mean()
    std = series.rolling(length).std()
    return ma + std_mult * std, ma, ma - std_mult * std

def calc_rsi(series, period=14):
    delta = series.diff()
    gain  = delta.clip(lower=0).rolling(period).mean()
    loss  = (-delta.clip(upper=0)).rolling(period).mean()
    rs    = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)

def calc_atr(df, period=14):
    hl = df["high"] - df["low"]
    hc = (df["high"] - df["close"].shift()).abs()
    lc = (df["low"]  - df["close"].shift()).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return tr.rolling(period).mean()

def get_ticker(symbol):
    data = safe_get(TICKER_URL)
    if not data:
        return None
    tickers = {t["symbol"]: t for t in data} if isinstance(data, list) else {}
    return tickers.get(symbol)

def analyze(symbol: str):
    print(f"\n{'='*60}")
    print(f"  {symbol}")
    print(f"{'='*60}")

    # Fetch 1h data (200 candles ~ 8 days)
    df1h = fetch_candles(symbol, "1h", 200)
    if df1h.empty:
        print(f"  [!] Khong lay duoc data. Token co the qua moi hoac sai ten.")
        return
    time.sleep(0.3)

    # Fetch 4h for trend
    df4h = fetch_candles(symbol, "4h", 100)
    time.sleep(0.3)

    c = df1h["close"]
    price = float(c.iloc[-1])

    # ── Indicators 1h ──────────────────────────────────────────
    bbu, bbm, bbl = calc_bb(c, 20, 2.0)
    rsi  = calc_rsi(c, 14)
    atr  = calc_atr(df1h, 14)

    cur_bbu  = float(bbu.iloc[-1])
    cur_bbm  = float(bbm.iloc[-1])
    cur_bbl  = float(bbl.iloc[-1])
    cur_rsi  = float(rsi.iloc[-1])
    cur_atr  = float(atr.iloc[-1])
    atr_pct  = cur_atr / price * 100
    bb_width = (cur_bbu - cur_bbl) / cur_bbm * 100  # BB width %

    # BB position (0 = at lower band, 100 = at upper band)
    bb_pos = (price - cur_bbl) / (cur_bbu - cur_bbl) * 100 if cur_bbu != cur_bbl else 50

    # ── Trend from 4h EMA50 ────────────────────────────────────
    trend_4h = "N/A"
    if not df4h.empty:
        ema50_4h = df4h["close"].ewm(span=50, adjust=False).mean()
        last_ema = float(ema50_4h.iloc[-1])
        last_c4  = float(df4h["close"].iloc[-1])
        trend_4h = "UP ↑" if last_c4 > last_ema else "DOWN ↓"

    # ── Volume spike ───────────────────────────────────────────
    vol24h_m = float(df1h["qav"].tail(24).sum()) / 1e6
    avg_vol_m = float(df1h["qav"].head(168).sum() / 7) / 1e6  # 7-day avg
    spike = vol24h_m / avg_vol_m if avg_vol_m > 0 else 0

    # ── 24h change ─────────────────────────────────────────────
    price_24h_ago = float(c.iloc[-25]) if len(c) >= 25 else price
    chg24h = (price - price_24h_ago) / price_24h_ago * 100

    # ── Signal check ───────────────────────────────────────────
    last = df1h.iloc[-1]
    o, h, l_p, cl = float(last["open"]), float(last["high"]), float(last["low"]), float(last["close"])
    rng = h - l_p
    lower_wick = min(o, cl) - l_p
    upper_wick = h - max(o, cl)
    pinbar_long  = lower_wick / rng >= 0.5 if rng > 0 else False
    pinbar_short = upper_wick / rng >= 0.5 if rng > 0 else False
    at_lower_bb  = l_p <= cur_bbl
    at_upper_bb  = h  >= cur_bbu

    # Signal forming?
    sig_long  = pinbar_long  and at_lower_bb and cur_rsi <= 45
    sig_short = pinbar_short and at_upper_bb and cur_rsi >= 55
    sig_watch_long  = at_lower_bb or cur_rsi <= 40  # Near signal
    sig_watch_short = at_upper_bb or cur_rsi >= 60

    # ── Recent highs/lows (support/resistance) ─────────────────
    recent = df1h.tail(72)  # 3 days
    res1 = float(recent["high"].max())
    sup1 = float(recent["low"].min())

    # BB squeeze detection
    bb_widths = []
    for i in range(50, len(df1h)):
        sub = df1h["close"].iloc[i-20:i]
        bu, bm, bl = float(sub.max()), sub.mean(), float(sub.min())
        w = (calc_bb(df1h["close"].iloc[i-20:i], 20, 2.0)[0].iloc[-1] -
             calc_bb(df1h["close"].iloc[i-20:i], 20, 2.0)[2].iloc[-1]) / float(bm) * 100
        bb_widths.append(w)
    squeeze = bb_width < np.percentile(bb_widths, 20) if bb_widths else False

    # ── Print ──────────────────────────────────────────────────
    def fmt_price(p):
        if p >= 100:   return f"${p:,.2f}"
        if p >= 1:     return f"${p:.4f}"
        if p >= 0.01:  return f"${p:.5f}"
        return f"${p:.8f}"

    print(f"\n  Gia hien tai : {fmt_price(price)}  ({chg24h:+.1f}% 24h)")
    print(f"  Bollinger BB : Upper {fmt_price(cur_bbu)}  |  Mid {fmt_price(cur_bbm)}  |  Lower {fmt_price(cur_bbl)}")
    print(f"  BB Position  : {bb_pos:.0f}%  {'[DUOI - LONG zone]' if bb_pos < 25 else '[TREN - SHORT zone]' if bb_pos > 75 else '[GIUA]'}")
    print(f"  BB Width     : {bb_width:.2f}%  {'<< SQUEEZE' if squeeze else ''}")
    print(f"  RSI 14       : {cur_rsi:.1f}  {'[OVERSOLD]' if cur_rsi < 30 else '[Bearish]' if cur_rsi < 45 else '[Bullish]' if cur_rsi > 55 else '[NEUTRAL]'}")
    print(f"  ATR 1h       : {fmt_price(cur_atr)}  ({atr_pct:.2f}%)  {'[HIGH VOL]' if atr_pct > 1 else '[LOW VOL]'}")
    print(f"  Trend 4h     : {trend_4h}")
    print(f"  Volume 24h   : ${vol24h_m:.0f}M  (avg7d ${avg_vol_m:.0f}M  spike {spike:.1f}x)  {'FIRE' if spike >= 3 else 'HOT' if spike >= 2 else ''}")
    print(f"  Support      : {fmt_price(sup1)}  (3d low)")
    print(f"  Resistance   : {fmt_price(res1)}  (3d high)")
    print()

    # Signal
    if sig_long:
        print(f"  >> SIGNAL: LONG  - Pin Bar duoi BB + RSI <= 45 (1h nay)")
    elif sig_short:
        print(f"  >> SIGNAL: SHORT - Pin Bar tren BB + RSI >= 55 (1h nay)")
    elif sig_watch_long:
        print(f"  >> WATCH LONG: Gia dang tiep can BB duoi hoac RSI thap")
    elif sig_watch_short:
        print(f"  >> WATCH SHORT: Gia dang tiep can BB tren hoac RSI cao")
    else:
        print(f"  >> NEUTRAL: Khong co tin hieu ro rang luc nay")

    # Price bar visualization
    bar_len = 30
    pos_int = int(bb_pos / 100 * bar_len)
    pos_int = max(0, min(bar_len - 1, pos_int))
    bar = ["-"] * bar_len
    bar[0] = "|"
    bar[bar_len // 2] = ":"
    bar[bar_len - 1] = "|"
    bar[pos_int] = "X"
    print(f"  BB Chart     : {''.join(bar)}  (X = gia hien tai)")
    print(f"                  Lower{'':>10}Mid{'':>10}Upper")

def main():
    # Default tokens + CLI args
    default_tokens = ["VELVETUSDT", "LABUSDT", "BREVUSDT", "BEATUSDT"]
    tokens_raw = sys.argv[1:] if len(sys.argv) > 1 else default_tokens

    symbols = [resolve(t) for t in tokens_raw]

    print(f"\n{'#'*60}")
    print(f"  CHART READER  |  {len(symbols)} tokens  |  TF: 1h")
    print(f"  Time: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'#'*60}")

    for sym in symbols:
        analyze(sym)
        time.sleep(0.5)

    print(f"\n{'#'*60}")
    print(f"  Done. BB Position: 0% = bang Lower, 100% = bang Upper")
    print(f"  SIGNAL = Pin Bar + BB touch + RSI filter + Trend")
    print(f"{'#'*60}\n")

if __name__ == "__main__":
    main()
