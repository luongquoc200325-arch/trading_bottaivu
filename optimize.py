"""
Quet tham so (grid search) + backtest dai ngay cho ETHUSDT.P.

Lay du lieu 1 LAN, sau do thu nhieu to hop:
    leverage x risk%/lenh x R:R x do chat bo loc (loose/strict)
Tach sinh-tin-hieu (phu thuoc filter + R:R) khoi mo-phong-tien (phu thuoc lev/risk)
de chay nhanh.

    python optimize.py --days 30
    python optimize.py --days 30 --no-trend
"""

import argparse

import numpy as np
import pandas as pd

from backtest_week import (
    SYMBOL, PRIMARY, fetch_paginated, add_indicators, build_bias_series, S,
    FEE_RATE, INITIAL_BALANCE,
)

# ---- Luoi quet ----
GRID_LEVERAGE = [5, 10, 20, 50]
GRID_RISK_PCT = [1, 2, 3]
GRID_RR = [2.0, 3.0]
FILTER_SETS = {
    "loose": dict(rsi_long_max=40, rsi_short_min=60, adx_max=45, volume_spike_mult=1.2),
    "strict": dict(rsi_long_max=30, rsi_short_min=70, adx_max=35, volume_spike_mult=1.5),
}


def signal_at_p(df, i, bias, p) -> dict | None:
    """Mirror strategy.evaluate, nhung nhan tham so filter/R:R tu p."""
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
    wick_ratio = S["pinbar_wick_ratio"]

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

        if (row["low"] <= bbl) and (lwick / rng >= wick_ratio):
            if bias == -1 or slope < S["slope_long_min"]:
                return None
            if pd.notna(rsi) and rsi > p["rsi_long_max"]:
                return None
            if pd.notna(adx) and adx > p["adx_max"]:
                return None
            if pd.notna(volma) and vol < volma * p["volume_spike_mult"]:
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
            return dict(long=True, entry=close, sl=sl, tp=close + dist * p["rr"],
                        sl_pct=dist / close * 100)

        if (row["high"] >= bbu) and (uwick / rng >= wick_ratio):
            if bias == 1 or slope > S["slope_short_max"]:
                return None
            if pd.notna(rsi) and rsi < p["rsi_short_min"]:
                return None
            if pd.notna(adx) and adx > p["adx_max"]:
                return None
            if pd.notna(volma) and vol < volma * p["volume_spike_mult"]:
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
            return dict(long=False, entry=close, sl=sl, tp=close - dist * p["rr"],
                        sl_pct=dist / close * 100)
    return None


def gen_signals(df, bias, filt, rr) -> dict:
    """Tao dict {candle_index: signal} cho 1 to hop (filter + R:R)."""
    p = {**filt, "rr": rr}
    out = {}
    for i in range(len(df)):
        s = signal_at_p(df, i, int(bias[i]), p)
        if s:
            out[i] = s
    return out


def simulate(df, signals: dict, leverage, risk_pct, tp_first=False):
    """Mo phong tien tren tap tin hieu cho truoc. Tra ve metrics.

    tp_first=False -> khi 1 nen cham ca TP lan SL, coi nhu SL truoc (bi quan).
    tp_first=True  -> coi nhu TP truoc (lac quan / gioi han tren).
    """
    balance = INITIAL_BALANCE
    peak = balance
    max_dd = 0.0
    pos = None
    trades = []
    highs = df["high"].to_numpy()
    lows = df["low"].to_numpy()

    for i in range(len(df)):
        if pos:
            hit_sl = (lows[i] <= pos["sl"]) if pos["long"] else (highs[i] >= pos["sl"])
            hit_tp = (highs[i] >= pos["tp"]) if pos["long"] else (lows[i] <= pos["tp"])
            if tp_first:
                exit_p = pos["tp"] if hit_tp else (pos["sl"] if hit_sl else None)
            else:
                exit_p = pos["sl"] if hit_sl else (pos["tp"] if hit_tp else None)
            if exit_p is not None:
                roe = ((exit_p - pos["entry"]) if pos["long"] else (pos["entry"] - exit_p)) / pos["entry"]
                pnl = pos["margin"] * leverage * roe - pos["margin"] * leverage * FEE_RATE * 2
                balance += pnl
                trades.append(pnl)
                peak = max(peak, balance)
                max_dd = max(max_dd, (peak - balance) / peak * 100 if peak else 0)
                pos = None
            continue
        if balance <= 0:
            break
        sig = signals.get(i)
        if sig and sig["sl_pct"] > 0:
            max_loss = balance * (risk_pct / 100)
            margin = min(max_loss / (leverage * (sig["sl_pct"] / 100)), balance)
            pos = {**sig, "margin": margin}

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    gw, gl = sum(wins), sum(losses)
    return dict(
        trades=len(trades), wins=len(wins),
        win_rate=(len(wins) / len(trades) * 100) if trades else 0,
        pf=(gw / abs(gl)) if gl != 0 else float("inf"),
        final=balance, ret=(balance - INITIAL_BALANCE) / INITIAL_BALANCE * 100,
        max_dd=max_dd,
    )


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--interval", default=PRIMARY, help="Khung chinh: 1m/3m/5m/15m...")
    ap.add_argument("--no-trend", action="store_true")
    a = ap.parse_args()

    print(f"Lay {a.days} ngay nen {a.interval} cho {SYMBOL} (phan trang)...")
    df = fetch_paginated(SYMBOL, a.interval, a.days)
    if df.empty:
        print("Khong lay duoc du lieu.")
        return
    df = add_indicators(df)
    print(f"  -> {len(df)} nen ({df.index[0]} -> {df.index[-1]} UTC)")

    if a.no_trend:
        bias = np.zeros(len(df), dtype=int)
    else:
        print("Lay 15m/1h cho loc xu huong...")
        bias = build_bias_series(df, a.days + 2).to_numpy()

    # Sinh tin hieu cho moi (filter, rr) - phan dat nhat, chi 2x2 = 4 lan
    sig_cache = {}
    for fname, filt in FILTER_SETS.items():
        for rr in GRID_RR:
            sig_cache[(fname, rr)] = gen_signals(df, bias, filt, rr)
            n = len(sig_cache[(fname, rr)])
            print(f"  signals[{fname}, RR={rr}] = {n} tin hieu")

    # Mo phong tien cho toan bo luoi, duoi CA HAI gia dinh
    def sweep(tp_first):
        res = []
        for fname in FILTER_SETS:
            for rr in GRID_RR:
                sigs = sig_cache[(fname, rr)]
                for lev in GRID_LEVERAGE:
                    for risk in GRID_RISK_PCT:
                        m = simulate(df, sigs, lev, risk, tp_first=tp_first)
                        res.append({"filter": fname, "rr": rr, "lev": lev,
                                    "risk": risk, **m})
        res.sort(key=lambda r: (r["final"], -r["max_dd"]), reverse=True)
        return res

    def report(title, res):
        print("\n" + "=" * 84)
        print(f"{title} | {SYMBOL} {a.interval} | {a.days} ngay | trend_filter={not a.no_trend}")
        print("=" * 84)
        print(f"{'filter':7} {'RR':>3} {'lev':>4} {'risk%':>5} {'lenh':>5} "
              f"{'win%':>6} {'PF':>5} {'ret%':>9} {'maxDD%':>7}")
        print("-" * 84)
        for r in res[:8]:
            print(f"{r['filter']:7} {r['rr']:>3} {r['lev']:>4} {r['risk']:>5} "
                  f"{r['trades']:>5} {r['win_rate']:>5.1f} {r['pf']:>5.2f} "
                  f"{r['ret']:>+8.1f} {r['max_dd']:>6.1f}")
        best = res[0]
        prof = [r for r in res if r["ret"] > 0]
        print(f"  -> Tot nhat: {best['filter']}/RR{best['rr']}/x{best['lev']}/{best['risk']}% "
              f"= {best['ret']:+.1f}% (win {best['win_rate']:.1f}%, PF {best['pf']:.2f})")
        print(f"  -> So to hop CO LAI: {len(prof)}/{len(res)}")

    res_pess = sweep(tp_first=False)
    res_opt = sweep(tp_first=True)
    report("BI QUAN (SL truoc khi ca hai cham)", res_pess)
    report("LAC QUAN (TP truoc) = GIOI HAN TREN", res_opt)
    print("\n" + "=" * 84)
    print("Win rate/PF thuc te nam GIUA hai bang tren. Neu ban LAC QUAN van am")
    print("thi chien luoc khong co edge. 1 thang la mau nho. DYOR!")


if __name__ == "__main__":
    main()
