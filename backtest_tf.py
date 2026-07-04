"""
Backtest nhanh de so sanh cac timeframe khac nhau.
Chay: python backtest_tf.py
"""
import sys
import os

# Patch PRIMARY_INTERVAL truoc khi import config
tf = sys.argv[1] if len(sys.argv) > 1 else "5m"
os.environ["PRIMARY_INTERVAL"] = tf

import pandas as pd
import strategy
from scanner import BinanceScanner
from config import (
    TOKEN_WATCHLIST, PRIMARY_INTERVAL, TREND_INTERVALS,
    LEVERAGE, INITIAL_BALANCE, RISK_PER_TRADE_PCT, FEE_RATE,
)


def _bias_at(trend_dfs, ts):
    biases = []
    for itv, df in trend_dfs.items():
        sub = df[df.index <= ts]
        if len(sub) >= 60:
            biases.append(strategy.trend_bias(sub))
    return strategy.combine_bias(biases)


def run(symbol, limit=500, use_trend=True):
    scanner = BinanceScanner()
    df = scanner.fetch_klines(symbol, PRIMARY_INTERVAL, limit=limit)
    if df.empty:
        return None

    trend_dfs = {}
    if use_trend:
        # Dung khung lon hon TF hien tai
        tf_map = {
            "1m":  ["15m", "1h"],
            "5m":  ["1h",  "4h"],
            "15m": ["1h",  "4h"],
            "1h":  ["4h",  "1d"],
        }
        higher_tfs = tf_map.get(PRIMARY_INTERVAL, ["1h", "4h"])
        for itv in higher_tfs:
            tdf = scanner.fetch_klines(symbol, itv, limit=limit)
            if not tdf.empty:
                trend_dfs[itv] = tdf

    balance = INITIAL_BALANCE
    trades = []
    position = None
    peak = balance
    max_dd = 0.0
    warmup = 60

    for i in range(warmup, len(df)):
        window = df.iloc[:i+1]
        bar = df.iloc[i]
        ts = df.index[i]

        if position:
            if position["long"]:
                hit_tp = bar["high"] >= position["tp"]
                hit_sl = bar["low"] <= position["sl"]
            else:
                hit_tp = bar["low"] <= position["tp"]
                hit_sl = bar["high"] >= position["sl"]
            exit_price = None
            if hit_sl:
                exit_price = position["sl"]
            elif hit_tp:
                exit_price = position["tp"]
            if exit_price is not None:
                roe = ((exit_price - position["entry"]) if position["long"]
                       else (position["entry"] - exit_price)) / position["entry"]
                notional = position["margin"] * LEVERAGE
                pnl = notional * roe - notional * FEE_RATE * 2
                balance += pnl
                trades.append(pnl)
                peak = max(peak, balance)
                max_dd = max(max_dd, (peak - balance) / peak * 100 if peak else 0)
                position = None
            continue

        bias = _bias_at(trend_dfs, ts) if use_trend else "NEUTRAL"
        sig = strategy.evaluate(window, htf_bias=bias)
        if sig.recommendation in ("STRONG_BUY", "STRONG_SELL") and sig.sl_pct and sig.sl_pct > 0:
            max_loss = balance * (RISK_PER_TRADE_PCT / 100)
            margin = min(max_loss / (LEVERAGE * sig.sl_pct / 100), balance * 0.95)
            position = {
                "long": sig.is_long, "entry": sig.entry_price,
                "sl": sig.sl_price, "tp": sig.tp_price, "margin": margin,
            }

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    pf = (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else float("inf")
    pf_str = f"{pf:.2f}" if pf != float("inf") else "INF"
    wr = len(wins) / len(trades) * 100 if trades else 0
    ret = (balance - INITIAL_BALANCE) / INITIAL_BALANCE * 100
    sign = "+" if ret >= 0 else ""
    print(f"  {symbol:<14} | lenh:{len(trades):>3} W{len(wins)}/L{len(losses)} "
          f"| WR:{wr:>5.1f}% | PF:{pf_str:>5} | {sign}{ret:.1f}% | DD:{max_dd:.1f}%")
    return {"trades": len(trades), "wins": len(wins), "losses": len(losses),
            "win_rate": wr, "profit_factor": pf, "return_pct": ret, "max_dd": max_dd}


if __name__ == "__main__":
    limit = 500
    print(f"\n{'='*75}")
    print(f"  TIMEFRAME COMPARISON | TF={PRIMARY_INTERVAL} | lev=x{int(LEVERAGE)} | RR={strategy.STRATEGY['rr_ratio']}")
    print(f"{'='*75}")
    print(f"  {'Symbol':<14} | {'Lenh':>4}        | {'WR':>7}  | {'PF':>6} | {'Return':>7} | {'MaxDD':>6}")
    print(f"  {'-'*70}")

    for symbol, _ in TOKEN_WATCHLIST:
        run(symbol, limit=limit, use_trend=True)

    print(f"\n  (no-trend):")
    for symbol, _ in TOKEN_WATCHLIST:
        run(symbol, limit=limit, use_trend=False)
    print()
