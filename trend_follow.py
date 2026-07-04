"""
Chien luoc TREND-FOLLOWING + backtest/sweep (doc lap, chi can requests+pandas+numpy).

Khac han pinbar reversal:
  - Vao: breakout kenh Donchian THUAN huong (EMA nhanh>cham) + ADX du manh
    + thuan bias khung lon (15m/1h).
  - Thoat: trailing stop Chandelier theo ATR (de winner chay), KHONG chot cung R:R.
  - Kiem tra stop BAO THU (so voi stop cu truoc khi noi) -> khong leak intrabar.

    python trend_follow.py --days 90 --interval 3m
    python trend_follow.py --days 90 --interval 15m --no-trend
"""

import argparse

import numpy as np
import pandas as pd

from backtest_week import (
    SYMBOL, fetch_paginated, build_bias_series, _rma,
    FEE_RATE, INITIAL_BALANCE,
)

# Co dinh
EMA_FAST, EMA_SLOW = 20, 50
ATR_LEN, ADX_LEN = 14, 14

# Luoi quet
GRID_DONCHIAN = [20, 40]
GRID_ATR_MULT = [2.0, 3.0]
GRID_ADX_MIN = [20, 25]
GRID_LEVERAGE = [5, 10]
GRID_RISK = [2, 3]


def add_trend_ind(df: pd.DataFrame, don_len: int) -> pd.DataFrame:
    df = df.copy()
    c, h, l = df["close"], df["high"], df["low"]
    df["EMA_F"] = c.ewm(span=EMA_FAST, adjust=False).mean()
    df["EMA_S"] = c.ewm(span=EMA_SLOW, adjust=False).mean()

    prev_c = c.shift()
    tr = pd.concat([(h - l), (h - prev_c).abs(), (l - prev_c).abs()], axis=1).max(axis=1)
    atr = _rma(tr, ATR_LEN)
    df["ATR"] = atr

    up_move = h.diff()
    dn_move = -l.diff()
    plus_dm = np.where((up_move > dn_move) & (up_move > 0), up_move, 0.0)
    minus_dm = np.where((dn_move > up_move) & (dn_move > 0), dn_move, 0.0)
    pdi = 100 * _rma(pd.Series(plus_dm, index=df.index), ADX_LEN) / atr.replace(0, np.nan)
    mdi = 100 * _rma(pd.Series(minus_dm, index=df.index), ADX_LEN) / atr.replace(0, np.nan)
    dx = 100 * (pdi - mdi).abs() / (pdi + mdi).replace(0, np.nan)
    df["ADX"] = _rma(dx, ADX_LEN)

    # Donchian cua don_len nen TRUOC (shift 1 -> khong dung nen hien tai)
    df["DON_U"] = h.rolling(don_len).max().shift(1)
    df["DON_L"] = l.rolling(don_len).min().shift(1)
    return df


def simulate(df, bias, atr_mult, adx_min, leverage, risk_pct):
    o = df["open"].to_numpy(); h = df["high"].to_numpy()
    l = df["low"].to_numpy(); c = df["close"].to_numpy()
    emaf = df["EMA_F"].to_numpy(); emas = df["EMA_S"].to_numpy()
    atr = df["ATR"].to_numpy(); adx = df["ADX"].to_numpy()
    donu = df["DON_U"].to_numpy(); donl = df["DON_L"].to_numpy()

    balance = INITIAL_BALANCE
    peak = balance
    max_dd = 0.0
    pos = None
    trades = []
    warmup = max(EMA_SLOW, ATR_LEN, 50) + 2

    for i in range(warmup, len(df)):
        if pos:
            # --- quan ly trailing stop (kiem tra stop CU truoc) ---
            if pos["long"]:
                if l[i] <= pos["stop"]:
                    exit_p = pos["stop"]
                else:
                    pos["hh"] = max(pos["hh"], h[i])
                    if not np.isnan(atr[i]):
                        pos["stop"] = max(pos["stop"], pos["hh"] - atr_mult * atr[i])
                    continue
            else:
                if h[i] >= pos["stop"]:
                    exit_p = pos["stop"]
                else:
                    pos["ll"] = min(pos["ll"], l[i])
                    if not np.isnan(atr[i]):
                        pos["stop"] = min(pos["stop"], pos["ll"] + atr_mult * atr[i])
                    continue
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
        if np.isnan(atr[i]) or np.isnan(donu[i]) or np.isnan(adx[i]) or atr[i] <= 0:
            continue
        if adx[i] < adx_min:
            continue

        long_ok = (c[i] > donu[i]) and (emaf[i] > emas[i]) and (bias[i] != -1)
        short_ok = (c[i] < donl[i]) and (emaf[i] < emas[i]) and (bias[i] != 1)
        if not (long_ok or short_ok):
            continue

        entry = c[i]
        if long_ok:
            stop = entry - atr_mult * atr[i]
            sl_pct = (entry - stop) / entry * 100
            is_long = True
        else:
            stop = entry + atr_mult * atr[i]
            sl_pct = (stop - entry) / entry * 100
            is_long = False
        if sl_pct <= 0:
            continue
        margin = min(balance * (risk_pct / 100) / (leverage * (sl_pct / 100)), balance)
        pos = {"long": is_long, "entry": entry, "stop": stop, "margin": margin,
               "hh": entry, "ll": entry}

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
    ap.add_argument("--days", type=int, default=90)
    ap.add_argument("--interval", default="3m")
    ap.add_argument("--no-trend", action="store_true")
    a = ap.parse_args()

    print(f"Lay {a.days} ngay nen {a.interval} cho {SYMBOL} (phan trang)...")
    base = fetch_paginated(SYMBOL, a.interval, a.days)
    if base.empty:
        print("Khong lay duoc du lieu.")
        return
    print(f"  -> {len(base)} nen ({base.index[0]} -> {base.index[-1]} UTC)")

    if a.no_trend:
        bias = np.zeros(len(base), dtype=int)
    else:
        print("Lay 15m/1h cho loc xu huong...")
        bias = build_bias_series(base, a.days + 2).to_numpy()

    results = []
    for don in GRID_DONCHIAN:
        df = add_trend_ind(base, don)
        for atr_m in GRID_ATR_MULT:
            for adx_min in GRID_ADX_MIN:
                for lev in GRID_LEVERAGE:
                    for risk in GRID_RISK:
                        m = simulate(df, bias, atr_m, adx_min, lev, risk)
                        results.append({"don": don, "atr": atr_m, "adx": adx_min,
                                        "lev": lev, "risk": risk, **m})

    results.sort(key=lambda r: (r["final"], -r["max_dd"]), reverse=True)

    print("\n" + "=" * 86)
    print(f"TREND-FOLLOWING | {SYMBOL} {a.interval} | {a.days} ngay | trend_filter={not a.no_trend}")
    print("=" * 86)
    print(f"{'don':>4} {'atrX':>5} {'adx':>4} {'lev':>4} {'risk%':>5} {'lenh':>5} "
          f"{'win%':>6} {'PF':>6} {'ret%':>9} {'maxDD%':>7}")
    print("-" * 86)
    for r in results[:12]:
        print(f"{r['don']:>4} {r['atr']:>5} {r['adx']:>4} {r['lev']:>4} {r['risk']:>5} "
              f"{r['trades']:>5} {r['win_rate']:>5.1f} {r['pf']:>6.2f} "
              f"{r['ret']:>+8.1f} {r['max_dd']:>6.1f}")
    best = results[0]
    prof = [r for r in results if r["ret"] > 0]
    print("\n  -> Tot nhat: "
          f"don{best['don']}/atrX{best['atr']}/adx{best['adx']}/x{best['lev']}/{best['risk']}% "
          f"= {best['ret']:+.1f}% (win {best['win_rate']:.1f}%, PF {best['pf']:.2f}, "
          f"{best['trades']} lenh, maxDD {best['max_dd']:.1f}%)")
    print(f"  -> So to hop CO LAI: {len(prof)}/{len(results)}")
    print("=" * 86)
    print("Backtest KHONG dam bao tuong lai. DYOR!")


if __name__ == "__main__":
    main()
