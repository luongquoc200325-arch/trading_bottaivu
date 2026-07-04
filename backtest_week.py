"""
Backtest DOC LAP (chi can requests + pandas + numpy).

Tu tinh chi bao bang pandas thuan -> KHONG can pandas-ta, KHONG dung cham numpy.
Sao chep dung logic cua strategy.py: Pin Bar @ Bollinger + loc RSI/ADX/Volume
+ loc xu huong da khung (15m/1h) + SL = MAX(rau pinbar, ATR), TP = rui ro * R:R.

Lay du DU LIEU 1 TUAN khung 1m bang phan trang (Binance gioi han 1000 nen/request).

    python backtest_week.py                 # 7 ngay, co loc da khung
    python backtest_week.py --days 7 --no-trend
"""

import argparse
import time

import numpy as np
import pandas as pd
import requests

# ---- Tham so (mirror config.py / STRATEGY) ----
SYMBOL = "ETHUSDT.P"
PRIMARY = "1m"
TREND_INTERVALS = ["15m", "1h"]

S = dict(
    bb_length=20, bb_std=2.0, pinbar_wick_ratio=0.5, lookback=5,
    slope_long_min=-0.03, slope_short_max=0.03,
    rsi_length=14, rsi_long_max=40, rsi_short_min=60,
    adx_length=14, adx_max=45,
    volume_ma_length=20, volume_spike_mult=1.2,
    atr_length=14, atr_sl_mult=1.0, rr_ratio=2.0,
    trend_ema_length=50,
)
LEVERAGE = 50.0
INITIAL_BALANCE = 100.0
RISK_PCT = 10.0
FEE_RATE = 0.0004

INTERVAL_MS = {"1m": 60_000, "3m": 180_000, "5m": 300_000,
               "15m": 900_000, "30m": 1_800_000, "1h": 3_600_000}
SPOT_URL = "https://api.binance.com/api/v3/klines"
FUTURES_URL = "https://fapi.binance.com/fapi/v1/klines"


# ----------------------------------------------------------------------
# Fetch (co phan trang)
# ----------------------------------------------------------------------
def fetch_paginated(symbol: str, interval: str, days: int) -> pd.DataFrame:
    if symbol.endswith(".P"):
        url, api_symbol = FUTURES_URL, symbol[:-2]
    else:
        url, api_symbol = SPOT_URL, symbol

    now_ms = int(time.time() * 1000)
    start = now_ms - days * 24 * 60 * 60 * 1000
    step = INTERVAL_MS[interval]
    rows = []
    while start < now_ms:
        params = {"symbol": api_symbol, "interval": interval,
                  "startTime": start, "limit": 1000}
        r = requests.get(url, params=params, timeout=15)
        r.raise_for_status()
        batch = r.json()
        if not batch:
            break
        rows.extend(batch)
        last_open = batch[-1][0]
        start = last_open + step
        if len(batch) < 1000:
            break
        time.sleep(0.15)  # nhe nhang voi rate limit

    if not rows:
        return pd.DataFrame()
    df = pd.DataFrame(rows, columns=[
        "open_time", "open", "high", "low", "close", "volume",
        "close_time", "qav", "trades", "tbb", "tbq", "ignore"])
    df = df.drop_duplicates("open_time")
    for c in ["open", "high", "low", "close", "volume"]:
        df[c] = pd.to_numeric(df[c], errors="coerce")
    df["dt"] = pd.to_datetime(df["open_time"], unit="ms")
    df["close_dt"] = pd.to_datetime(df["close_time"], unit="ms")
    return df.set_index("dt")


# ----------------------------------------------------------------------
# Indicators (pandas thuan)
# ----------------------------------------------------------------------
def _rma(s, length):
    return s.ewm(alpha=1.0 / length, adjust=False).mean()


def add_indicators(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    c, h, l = df["close"], df["high"], df["low"]

    bbm = c.rolling(S["bb_length"]).mean()
    std = c.rolling(S["bb_length"]).std(ddof=0)
    df["BBM"] = bbm
    df["BBU"] = bbm + S["bb_std"] * std
    df["BBL"] = bbm - S["bb_std"] * std

    delta = c.diff()
    up = delta.clip(lower=0)
    dn = -delta.clip(upper=0)
    rs = _rma(up, S["rsi_length"]) / _rma(dn, S["rsi_length"]).replace(0, np.nan)
    df["RSI"] = 100 - 100 / (1 + rs)

    prev_c = c.shift()
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr = _rma(tr, S["atr_length"])
    df["ATR"] = atr

    up_move = h.diff()
    dn_move = -l.diff()
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    plus_di = 100 * _rma(pd.Series(plus_dm, index=df.index), S["adx_length"]) / atr.replace(0, np.nan)
    minus_di = 100 * _rma(pd.Series(minus_dm, index=df.index), S["adx_length"]) / atr.replace(0, np.nan)
    dx = 100 * (plus_di - minus_di).abs() / (plus_di + minus_di).replace(0, np.nan)
    df["ADX"] = _rma(dx, S["adx_length"])

    df["EMA"] = c.ewm(span=S["trend_ema_length"], adjust=False).mean()
    df["VOL_MA"] = df["volume"].rolling(S["volume_ma_length"]).mean()
    return df


# ----------------------------------------------------------------------
# Trend bias da khung -> map vao tung nen 1m (khong leak tuong lai)
# ----------------------------------------------------------------------
def build_bias_series(df1m: pd.DataFrame, trend_days: int) -> pd.Series:
    biases = []
    for itv in TREND_INTERVALS:
        d = fetch_paginated(SYMBOL, itv, trend_days)
        if d.empty:
            continue
        d = add_indicators(d)
        b = pd.Series(np.where(d["close"] > d["EMA"], 1,
                      np.where(d["close"] < d["EMA"], -1, 0)), index=d["close_dt"])
        b = b.sort_index()
        # gan moi nen 1m bias cua nen HTF da DONG gan nhat (merge_asof backward)
        merged = pd.merge_asof(
            pd.DataFrame({"t": df1m["close_dt"].values}).sort_values("t"),
            pd.DataFrame({"t": b.index, "v": b.values}).sort_values("t"),
            on="t", direction="backward")
        biases.append(merged["v"].fillna(0).to_numpy())
    if not biases:
        return pd.Series(0, index=range(len(df1m)))
    arr = np.vstack(biases)
    # dong thuan moi tinh UP(1)/DOWN(-1), lech -> NEUTRAL(0)
    consensus = np.where((arr == 1).all(0), 1, np.where((arr == -1).all(0), -1, 0))
    return pd.Series(consensus, index=range(len(df1m)))


# ----------------------------------------------------------------------
# Logic tin hieu (mirror strategy.evaluate) tren nen index i
# ----------------------------------------------------------------------
def signal_at(df: pd.DataFrame, i: int, bias: int) -> dict | None:
    if i < max(S["bb_length"], S["adx_length"]) + 5:
        return None
    last = df.iloc[i]
    close = last["close"]
    bbm_now, bbm_prev3 = df["BBM"].iloc[i], df["BBM"].iloc[i - 3]
    if pd.isna(bbm_now) or pd.isna(bbm_prev3) or bbm_prev3 == 0:
        return None
    slope = (bbm_now - bbm_prev3) / bbm_prev3 * 100
    atr = last["ATR"]
    atr_dist = atr * S["atr_sl_mult"] if pd.notna(atr) else 0.0
    rsi, adx, vol, volma = last["RSI"], last["ADX"], last["volume"], last["VOL_MA"]

    for j in range(0, S["lookback"]):
        k = i - j
        row = df.iloc[k]
        bbl, bbu = df["BBL"].iloc[k], df["BBU"].iloc[k]
        if pd.isna(bbl) or pd.isna(bbu):
            continue
        rng = row["high"] - row["low"]
        if rng <= 0:
            continue
        lwick = min(row["open"], row["close"]) - row["low"]
        uwick = row["high"] - max(row["open"], row["close"])

        # LONG
        if (row["low"] <= bbl) and (lwick / rng >= S["pinbar_wick_ratio"]):
            if bias == -1 or slope < S["slope_long_min"]:
                return None
            if pd.notna(rsi) and rsi > S["rsi_long_max"]:
                return None
            if pd.notna(adx) and adx > S["adx_max"]:
                return None
            if pd.notna(volma) and vol < volma * S["volume_spike_mult"]:
                return None
            if j > 0:
                if not (last["close"] > last["open"]):
                    continue
                if df["low"].iloc[k + 1:i + 1].min() < row["low"]:
                    continue
            sl = min(row["low"], close - atr_dist) * 0.999
            dist = close - sl
            if dist <= 0:
                continue
            return dict(long=True, entry=close, sl=sl, tp=close + dist * S["rr_ratio"],
                        sl_pct=dist / close * 100)

        # SHORT
        if (row["high"] >= bbu) and (uwick / rng >= S["pinbar_wick_ratio"]):
            if bias == 1 or slope > S["slope_short_max"]:
                return None
            if pd.notna(rsi) and rsi < S["rsi_short_min"]:
                return None
            if pd.notna(adx) and adx > S["adx_max"]:
                return None
            if pd.notna(volma) and vol < volma * S["volume_spike_mult"]:
                return None
            if j > 0:
                if not (last["close"] < last["open"]):
                    continue
                if df["high"].iloc[k + 1:i + 1].max() > row["high"]:
                    continue
            sl = max(row["high"], close + atr_dist) * 1.001
            dist = sl - close
            if dist <= 0:
                continue
            return dict(long=False, entry=close, sl=sl, tp=close - dist * S["rr_ratio"],
                        sl_pct=dist / close * 100)
    return None


# ----------------------------------------------------------------------
# Simulate
# ----------------------------------------------------------------------
def run(days: int, use_trend: bool):
    print(f"Lay {days} ngay nen 1m cho {SYMBOL} ...")
    df = fetch_paginated(SYMBOL, PRIMARY, days)
    if df.empty:
        print("Khong lay duoc du lieu.")
        return
    df = add_indicators(df)
    print(f"  -> {len(df)} nen ({df.index[0]} UTC -> {df.index[-1]} UTC)")

    if use_trend:
        print("Lay khung 15m/1h cho loc xu huong ...")
        bias = build_bias_series(df, days + 2).to_numpy()
    else:
        bias = np.zeros(len(df), dtype=int)

    balance = INITIAL_BALANCE
    peak = balance
    max_dd = 0.0
    pos = None
    trades = []

    for i in range(len(df)):
        bar = df.iloc[i]
        if pos:
            hit_sl = (bar["low"] <= pos["sl"]) if pos["long"] else (bar["high"] >= pos["sl"])
            hit_tp = (bar["high"] >= pos["tp"]) if pos["long"] else (bar["low"] <= pos["tp"])
            exit_p = pos["sl"] if hit_sl else (pos["tp"] if hit_tp else None)  # SL uu tien
            if exit_p is not None:
                roe = ((exit_p - pos["entry"]) if pos["long"] else (pos["entry"] - exit_p)) / pos["entry"]
                pnl = pos["margin"] * LEVERAGE * roe - pos["margin"] * LEVERAGE * FEE_RATE * 2
                balance += pnl
                trades.append({"pnl": pnl, "long": pos["long"], "tp": hit_sl is False})
                peak = max(peak, balance)
                max_dd = max(max_dd, (peak - balance) / peak * 100 if peak else 0)
                pos = None
            continue

        sig = signal_at(df, i, int(bias[i]))
        if sig and sig["sl_pct"] > 0 and balance > 0:
            max_loss = balance * (RISK_PCT / 100)
            margin = min(max_loss / (LEVERAGE * (sig["sl_pct"] / 100)), balance)
            pos = {**sig, "margin": margin}

    wins = [t for t in trades if t["pnl"] > 0]
    losses = [t for t in trades if t["pnl"] <= 0]
    gross_w = sum(t["pnl"] for t in wins)
    gross_l = sum(t["pnl"] for t in losses)

    print("\n" + "=" * 56)
    print(f"KET QUA BACKTEST {SYMBOL} | {days} ngay | lev x{int(LEVERAGE)} "
          f"| risk {RISK_PCT:.0f}% | trend_filter={use_trend}")
    print("=" * 56)
    print(f"  So lenh:       {len(trades)}  (Win {len(wins)} / Loss {len(losses)})")
    if trades:
        print(f"  Win rate:      {len(wins)/len(trades)*100:.1f}%")
    pf = (gross_w / abs(gross_l)) if gross_l != 0 else float("inf")
    print(f"  Profit factor: {pf:.2f}")
    print(f"  Balance:       ${INITIAL_BALANCE:.2f} -> ${balance:.2f} "
          f"({(balance-INITIAL_BALANCE)/INITIAL_BALANCE*100:+.1f}%)")
    print(f"  Max drawdown:  {max_dd:.1f}%")
    if trades:
        print(f"  Lenh lai TB:   ${(gross_w/len(wins)) if wins else 0:+.2f} | "
              f"Lenh lo TB: ${(gross_l/len(losses)) if losses else 0:+.2f}")
    print("=" * 56)
    print("Luu y: backtest KHONG dam bao tuong lai. Chi bao tu tinh bang pandas, ")
    print("co the lech nho so voi pandas-ta nhung logic vao/ra giong live. DYOR!")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--no-trend", action="store_true")
    a = ap.parse_args()
    run(a.days, use_trend=not a.no_trend)
