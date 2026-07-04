"""
Backtest chien luoc tren du lieu lich su Binance.

Mo phong tin hieu nen-theo-nen (khong nhin tuong lai) + TP/SL + sizing + phi,
dung dung strategy.evaluate() nhu live de ket qua dang tin cay.

IMPROVEMENTS v2:
- Multi-symbol: chay backtest tren tat ca TOKEN_WATCHLIST
- Portfolio report: tong ket cuoi cung cho tat ca symbols
- Squeeze stats: dem so luong tin hieu tu BB Squeeze
- Chi tiet hon: Avg Win / Avg Loss / Sharpe rough
- So sanh v1 vs v2 strategy qua --compare flag
- Export CSV ket qua

    python backtest.py
    python backtest.py --limit 1000
    python backtest.py --no-trend
    python backtest.py --symbol BTCUSDT.P
    python main.py --backtest
"""

import argparse
import csv
import os
from datetime import datetime

import pandas as pd

import strategy
from scanner import BinanceScanner
from config import (
    TOKEN_WATCHLIST, PRIMARY_INTERVAL, TREND_INTERVALS,
    LEVERAGE, INITIAL_BALANCE, RISK_PER_TRADE_PCT, FEE_RATE, SLIPPAGE_RATE,
)
from utils import logger


def _bias_at(trend_dfs: dict[str, pd.DataFrame], ts) -> str:
    """Bias da khung tinh tai thoi diem ts (chi dung nen <= ts -> khong leak tuong lai)."""
    biases = []
    for itv, df in trend_dfs.items():
        sub = df[df.index <= ts]
        if len(sub) >= 60:
            biases.append(strategy.trend_bias(sub))
    return strategy.combine_bias(biases)


def backtest_symbol(symbol: str, limit: int = 1000, use_trend: bool = True) -> dict:
    """
    Backtest mot symbol. Tra ve dict ket qua hoac {} neu loi.
    Moi lenh:
      - sizing: margin = min(max_loss / (lev * sl_pct%), balance)
      - PnL = margin * lev * roe - notional * fee * 2 (ca entry va exit)
      - Priority SL (neu ca SL va TP xay ra trong cung 1 nen -> tinh SL)
    """
    scanner = BinanceScanner()
    df = scanner.fetch_klines(symbol, PRIMARY_INTERVAL, limit=limit)
    if df.empty:
        logger.error(f"Khong co du lieu cho {symbol}")
        return {}

    trend_dfs = {}
    if use_trend:
        for itv in TREND_INTERVALS:
            tdf = scanner.fetch_klines(symbol, itv, limit=limit)
            if not tdf.empty:
                trend_dfs[itv] = tdf

    balance = INITIAL_BALANCE
    trades = []
    trade_details = []
    position = None
    peak = balance
    max_dd = 0.0
    warmup = 60
    squeeze_signals = 0
    consecutive_losses = 0
    max_consec_losses = 0

    for i in range(warmup, len(df)):
        window = df.iloc[: i + 1]
        bar = df.iloc[i]
        ts = df.index[i]

        # --- quan ly lenh dang mo ---
        if position:
            if position["long"]:
                hit_tp = bar["high"] >= position["tp"]
                hit_sl = bar["low"] <= position["sl"]
            else:
                hit_tp = bar["low"] <= position["tp"]
                hit_sl = bar["high"] >= position["sl"]

            exit_price = None
            exit_type = None
            # Uu tien SL (worst-case assumption)
            if hit_sl:
                exit_price = position["sl"]
                exit_type = "SL"
            elif hit_tp:
                exit_price = position["tp"]
                exit_type = "TP"

            if exit_price is not None:
                # Slippage lam xau gia exit:
                # - SL hit: LONG thoat thap hon, SHORT thoat cao hon (tuot them)
                # - TP hit: LONG thoat thap hon, SHORT thoat cao hon (khong dat duoc
                if exit_type == "SL":
                    if position["long"]:
                        exit_price *= (1 - SLIPPAGE_RATE)  # Thoat thap hon SL
                    else:
                        exit_price *= (1 + SLIPPAGE_RATE)  # Thoat cao hon SL
                else:  # TP
                    if position["long"]:
                        exit_price *= (1 - SLIPPAGE_RATE)  # TP khong dat duoc full
                    else:
                        exit_price *= (1 + SLIPPAGE_RATE)  # TP khong dat duoc full
                roe = ((exit_price - position["entry"]) if position["long"]
                       else (position["entry"] - exit_price)) / position["entry"]
                notional = position["margin"] * LEVERAGE
                pnl = notional * roe - notional * FEE_RATE * 2
                balance += pnl
                is_win = pnl > 0

                if is_win:
                    consecutive_losses = 0
                else:
                    consecutive_losses += 1
                    max_consec_losses = max(max_consec_losses, consecutive_losses)

                trades.append(pnl)
                trade_details.append({
                    "ts": ts,
                    "symbol": symbol,
                    "direction": "LONG" if position["long"] else "SHORT",
                    "entry": position["entry"],
                    "sl": position["sl"],
                    "tp": position["tp"],
                    "exit": exit_price,
                    "exit_type": exit_type,
                    "pnl": round(pnl, 4),
                    "balance": round(balance, 4),
                    "squeeze": position.get("squeeze", False),
                })
                peak = max(peak, balance)
                max_dd = max(max_dd, (peak - balance) / peak * 100 if peak else 0)
                position = None

            continue  # khong tim tin hieu moi trong khi co lenh

        # --- tim tin hieu moi ---
        bias = _bias_at(trend_dfs, ts) if use_trend else "NEUTRAL"
        sig = strategy.evaluate(window, htf_bias=bias)

        if sig.recommendation in ("STRONG_BUY", "STRONG_SELL") and sig.sl_pct and sig.sl_pct > 0:
            max_loss = balance * (RISK_PER_TRADE_PCT / 100)
            sl_pct_ratio = sig.sl_pct / 100
            margin = min(max_loss / (LEVERAGE * sl_pct_ratio), balance * 0.95)

            # Ap dung slippage vao gia entry (entry thuc te xau hon gia tin hieu)
            raw_entry = sig.entry_price
            if sig.is_long:
                actual_entry = raw_entry * (1 + SLIPPAGE_RATE)  # Mua cao hon
            else:
                actual_entry = raw_entry * (1 - SLIPPAGE_RATE)  # Ban thap hon

            if sig.squeeze:
                squeeze_signals += 1

            position = {
                "long": sig.is_long,
                "entry": actual_entry,
                "sl": sig.sl_price,
                "tp": sig.tp_price,
                "margin": margin,
                "squeeze": sig.squeeze,
            }

    # --- Dong lenh cuoi neu van con mo (dung gia close cuoi) ---
    if position and len(df) > 0:
        last_close = df.iloc[-1]["close"]
        roe = ((last_close - position["entry"]) if position["long"]
               else (position["entry"] - last_close)) / position["entry"]
        notional = position["margin"] * LEVERAGE
        pnl = notional * roe - notional * FEE_RATE * 2
        balance += pnl
        trades.append(pnl)

    wins = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    avg_win = sum(wins) / len(wins) if wins else 0
    avg_loss = sum(losses) / len(losses) if losses else 0

    return {
        "symbol": symbol,
        "candles": len(df),
        "trades": len(trades),
        "wins": len(wins),
        "losses": len(losses),
        "win_rate": (len(wins) / len(trades) * 100) if trades else 0,
        "final_balance": balance,
        "return_pct": (balance - INITIAL_BALANCE) / INITIAL_BALANCE * 100,
        "max_drawdown_pct": max_dd,
        "profit_factor": (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else float("inf"),
        "avg_win": avg_win,
        "avg_loss": avg_loss,
        "squeeze_signals": squeeze_signals,
        "max_consec_losses": max_consec_losses,
        "trade_details": trade_details,
    }


def print_result(r: dict):
    """In ket qua backtest mot symbol ra console."""
    symbol = r["symbol"]
    pf = r["profit_factor"]
    pf_str = f"{pf:.2f}" if pf != float("inf") else "INF"
    ret_sign = "+" if r["return_pct"] >= 0 else ""

    print(f"\n" + "-"*55)
    print(f"  {symbol}  ({r['candles']} nen  |  {PRIMARY_INTERVAL})")
    print("-"*55)
    print(f"  Tong lenh:        {r['trades']:>4}   (W {r['wins']} / L {r['losses']})")
    print(f"  Win rate:         {r['win_rate']:>6.1f}%")
    print(f"  Profit factor:    {pf_str:>6}")
    print(f"  Avg Win:         ${r['avg_win']:>8.3f}  |  Avg Loss: ${r['avg_loss']:>8.3f}")
    print(f"  Squeeze signals:  {r['squeeze_signals']:>4}  / {r['trades']} lenh")
    print(f"  Max consec loss:  {r['max_consec_losses']:>4}")
    print(f"  Balance:         ${INITIAL_BALANCE:.2f}  ->  ${r['final_balance']:.2f}  ({ret_sign}{r['return_pct']:.1f}%)")
    print(f"  Max drawdown:    {r['max_drawdown_pct']:>6.1f}%")


def export_csv(results: list[dict], output_dir: str = "."):
    """Xuat tat ca trade details ra CSV."""
    ts_str = datetime.now().strftime("%Y%m%d_%H%M%S")
    csv_path = os.path.join(output_dir, f"backtest_{ts_str}.csv")
    fieldnames = ["ts", "symbol", "direction", "entry", "sl", "tp",
                  "exit", "exit_type", "pnl", "balance", "squeeze"]
    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        for r in results:
            for row in r.get("trade_details", []):
                writer.writerow(row)
    print(f"\n  [CSV] Da xuat chi tiet lenh: {csv_path}")
    return csv_path


def print_portfolio_summary(results: list[dict]):
    """Tong hop ket qua tat ca symbols."""
    total_trades = sum(r["trades"] for r in results)
    total_wins = sum(r["wins"] for r in results)
    total_losses = sum(r["losses"] for r in results)
    all_pnls = [d["pnl"] for r in results for d in r.get("trade_details", [])]
    wins_pnl = [p for p in all_pnls if p > 0]
    losses_pnl = [p for p in all_pnls if p <= 0]
    portfolio_pf = (sum(wins_pnl) / abs(sum(losses_pnl))) if losses_pnl and sum(losses_pnl) != 0 else float("inf")
    portfolio_pf_str = f"{portfolio_pf:.2f}" if portfolio_pf != float("inf") else "INF"

    print("\n" + "="*55)
    print(f"  PORTFOLIO SUMMARY ({len(results)} symbols)")
    print("="*55)
    print(f"  Tong lenh:     {total_trades:>5}  (W {total_wins} / L {total_losses})")
    print(f"  Win rate:      {(total_wins/total_trades*100 if total_trades else 0):>6.1f}%")
    print(f"  Profit factor: {portfolio_pf_str:>6}")
    print(f"  Total PnL:    ${sum(all_pnls):>+.3f}")
    print("="*55)


def main():
    parser = argparse.ArgumentParser(description="Backtest chien luoc v2")
    parser.add_argument("--limit", type=int, default=1000, help="So nen (max 1000/req Binance)")
    parser.add_argument("--no-trend", action="store_true", help="Tat loc da khung")
    parser.add_argument("--symbol", type=str, default=None, help="Chi backtest 1 symbol (vd BTCUSDT.P)")
    parser.add_argument("--no-csv", action="store_true", help="Khong xuat CSV")
    args, _ = parser.parse_known_args()

    use_trend = not args.no_trend

    print("=" * 55)
    print(f"  BACKTEST v2 | tf={PRIMARY_INTERVAL} | lev=x{int(LEVERAGE)}")
    print(f"  risk={RISK_PER_TRADE_PCT}% | RR={strategy.STRATEGY['rr_ratio']} | trend={use_trend}")
    print(f"  RSI: long<={strategy.STRATEGY['rsi_long_max']} short>={strategy.STRATEGY['rsi_short_min']}")
    print(f"  ATR mult={strategy.STRATEGY['atr_sl_mult']} | Vol mult={strategy.STRATEGY['volume_spike_mult']}")
    print(f"  Fee={FEE_RATE*100:.3f}%/fill x2 | Slippage={SLIPPAGE_RATE*100:.3f}%/fill x2")
    print("=" * 55)

    watchlist = TOKEN_WATCHLIST
    if args.symbol:
        watchlist = [(args.symbol, "BINANCE")]

    all_results = []
    for symbol, _ in watchlist:
        print(f"\n[*] Dang backtest {symbol} ...")
        r = backtest_symbol(symbol, limit=args.limit, use_trend=use_trend)
        if r:
            print_result(r)
            all_results.append(r)

    if len(all_results) > 1:
        print_portfolio_summary(all_results)

    if all_results and not args.no_csv:
        export_csv(all_results)

    print("\n  [!] Ket qua backtest KHONG dam bao loi nhuan tuong lai. DYOR!")


if __name__ == "__main__":
    main()
