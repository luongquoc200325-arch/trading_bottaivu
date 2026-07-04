"""
Long-Period Backtest — 6 thang den 1 nam, nhieu pair.

PERFORMANCE FIX: Pre-compute indicators tren toan bo DF mot lan (O(n))
thay vi goi compute_indicators moi nen (O(n^2)).

Features:
  - Multi-page fetch: vuot gioi han 1000 nen/req cua Binance
  - Auto pair selection: fetch Binance Futures, loc vol 24h > THRESHOLD
  - Pre-computed indicators: chay nhanh du lieu lon
  - Trend filter don gian: EMA slope tren 1h/4h data
  - Fee + Slippage day du
  - CSV export + Portfolio ranking

Usage:
    python backtest_long.py                       # 6 thang, vol > 50M$
    python backtest_long.py --days 365            # 1 nam
    python backtest_long.py --min-vol 100         # vol > 100M$
    python backtest_long.py --max-pairs 20        # gioi han 20 pairs
    python backtest_long.py --tf 15m              # khung 15m
    python backtest_long.py --no-trend            # tat trend filter (nhanh 3x)
"""

import argparse
import csv
import os
import sys
import time
from datetime import datetime, timezone

import numpy as np
import pandas as pd
import pandas_ta as pta

# Patch TF truoc khi import config
for i, a in enumerate(sys.argv):
    if a == "--tf" and i + 1 < len(sys.argv):
        os.environ["PRIMARY_INTERVAL"] = sys.argv[i + 1]
        break

import strategy as strat_mod
from config import (
    PRIMARY_INTERVAL, LEVERAGE,
    INITIAL_BALANCE, RISK_PER_TRADE_PCT,
    FEE_RATE, SLIPPAGE_RATE,
    STRATEGY as S,
)
from utils import logger

FUTURES_KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"
FUTURES_TICKER_URL = "https://fapi.binance.com/fapi/v1/ticker/24hr"
FUTURES_INFO_URL   = "https://fapi.binance.com/fapi/v1/exchangeInfo"

EXCLUDE_PREFIXES = ("USDC", "FDUSD", "BUSD", "DAI", "TUSD", "AEUR", "EUR")
EXCLUDE_EXACT    = {"USDCUSDT", "FDUSDUSDT", "BUSDUSDT"}
REQ_DELAY        = 0.5    # 2 req/giay - an toan hon sau khi bi rate limit


# ======================================================================
# Pair screener
# ======================================================================
def get_high_vol_pairs(min_vol_m: float = 50.0) -> list[str]:
    min_vol = min_vol_m * 1_000_000
    try:
        info    = __import__("requests").get(FUTURES_INFO_URL, timeout=15).json()
        time.sleep(REQ_DELAY)
        tickers = __import__("requests").get(FUTURES_TICKER_URL, timeout=15).json()
    except Exception as e:
        logger.error(f"Loi lay pairs: {e}")
        return []

    valid = {
        s["symbol"] for s in info.get("symbols", [])
        if s.get("quoteAsset") == "USDT"
        and s.get("status") == "TRADING"
        and s.get("contractType") == "PERPETUAL"
        and s.get("underlyingType") == "COIN"
        and not s["symbol"].startswith(EXCLUDE_PREFIXES)
        and s["symbol"] not in EXCLUDE_EXACT
    }

    pairs = sorted(
        [(t["symbol"], float(t.get("quoteVolume", 0)))
         for t in tickers
         if t["symbol"] in valid and float(t.get("quoteVolume", 0)) >= min_vol],
        key=lambda x: x[1], reverse=True
    )

    print(f"\n  [Pairs] Tim thay {len(pairs)} pairs voi vol 24h > {min_vol_m:.0f}M$")
    for i, (sym, vol) in enumerate(pairs, 1):
        print(f"    {i:>3}. {sym:<15}  Vol: ${vol/1e6:,.0f}M")
    return [p[0] for p in pairs]


# ======================================================================
# Multi-page klines fetcher
# ======================================================================
def fetch_all_klines(symbol: str, interval: str, days: int,
                     end_offset: int = 0) -> pd.DataFrame:
    """Lay toan bo nen trong `days` ngay qua nhieu trang API.
    end_offset: so ngay tinh tu hom nay de dich lui diem ket thuc.
    Vd: days=730, end_offset=365 => lay du lieu tu 2Y truoc den 1Y truoc.
    """
    import requests
    now_ms   = int(datetime.now(timezone.utc).timestamp() * 1000)
    end_ms   = now_ms - end_offset * 24 * 3600 * 1000
    start_ms = end_ms - days * 24 * 3600 * 1000
    api_sym  = symbol[:-2] if symbol.endswith(".P") else symbol

    frames, cur = [], start_ms
    while cur < end_ms:
        try:
            resp = requests.get(FUTURES_KLINES_URL,
                                params={"symbol": api_sym, "interval": interval,
                                        "startTime": cur, "endTime": end_ms,
                                        "limit": 1000},
                                timeout=20)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            logger.warning(f"  [{symbol} {interval}] fetch loi: {e}")
            break

        if not data:
            break

        df = pd.DataFrame(data, columns=[
            "timestamp","open","high","low","close","volume",
            "close_time","qav","n_trades","tbbase","tbquote","ignore"])
        for c in ["open","high","low","close","volume"]:
            df[c] = pd.to_numeric(df[c], errors="coerce")
        df["dt"] = pd.to_datetime(df["timestamp"], unit="ms", utc=True)
        df.set_index("dt", inplace=True)
        frames.append(df[["open","high","low","close","volume"]])

        last_close_ms = int(data[-1][6])
        if last_close_ms >= end_ms or len(data) < 1000:
            break
        cur = last_close_ms + 1
        time.sleep(REQ_DELAY)

    if not frames:
        return pd.DataFrame()
    out = pd.concat(frames)
    out = out[~out.index.duplicated(keep="first")].sort_index()
    return out


# ======================================================================
# Pre-computed indicators (O(n) approach)
# ======================================================================
def compute_all_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """
    Tinh toan chi bao tren TOAN BO DataFrame mot lan duy nhat.
    Nhanh hon O(n^2) theo nen rat nhieu.
    """
    df = df.copy()
    # Bollinger Bands
    bb = pta.bbands(df["close"], length=S["bb_length"], std=S["bb_std"])
    if bb is not None:
        df = pd.concat([df, bb], axis=1)
    # RSI
    df["RSI"] = pta.rsi(df["close"], length=S["rsi_length"])
    # ADX
    adx = pta.adx(df["high"], df["low"], df["close"], length=S["adx_length"])
    if adx is not None:
        df = pd.concat([df, adx], axis=1)
    # ATR
    df["ATR"] = pta.atr(df["high"], df["low"], df["close"], length=S["atr_length"])
    # Volume MA
    df["vol_ma"] = df["volume"].rolling(S["volume_ma_length"]).mean()
    # BB width (for squeeze)
    bbu_c = next((c for c in df.columns if c.startswith("BBU")), None)
    bbl_c = next((c for c in df.columns if c.startswith("BBL")), None)
    bbm_c = next((c for c in df.columns if c.startswith("BBM")), None)
    if bbu_c and bbl_c and bbm_c:
        df["bb_width"] = (df[bbu_c] - df[bbl_c]) / df[bbm_c].replace(0, np.nan)
        df["bb_width_avg"] = df["bb_width"].rolling(S.get("squeeze_lookback", 20)).mean()
        df["squeeze"] = df["bb_width"] < df["bb_width_avg"] * S.get("squeeze_threshold", 0.85)
    df["bbu_c"] = bbu_c
    df["bbl_c"] = bbl_c
    df["bbm_c"] = bbm_c
    return df


def get_htf_bias_series(htf_dfs: dict[str, pd.DataFrame],
                        primary_index: pd.DatetimeIndex) -> pd.Series:
    """
    Tinh HTF bias tai moi thoi diem cua primary_index.
    Su dung EMA tren HF data, forward-fill de match primary index.
    Tra ve Series: UP / DOWN / NEUTRAL.
    """
    if not htf_dfs:
        return pd.Series("NEUTRAL", index=primary_index)

    bias_frames = []
    ema_len = S["trend_ema_length"]

    for itv, df in htf_dfs.items():
        ema = pta.ema(df["close"], length=ema_len)
        if ema is None or ema.empty:
            continue
        b = pd.Series("NEUTRAL", index=df.index, dtype=str)
        b[df["close"] > ema] = "UP"
        b[df["close"] < ema] = "DOWN"
        # reindex + forward-fill xuong primary TF
        b_reindexed = b.reindex(primary_index, method="ffill")
        bias_frames.append(b_reindexed)

    if not bias_frames:
        return pd.Series("NEUTRAL", index=primary_index)

    # Combine: tat ca phai dong thuan (2 TF)
    combined = pd.Series("NEUTRAL", index=primary_index, dtype=str)
    if len(bias_frames) == 1:
        combined = bias_frames[0].fillna("NEUTRAL")
    else:
        ups   = bias_frames[0] == "UP"
        downs = bias_frames[0] == "DOWN"
        for b in bias_frames[1:]:
            ups   = ups   & (b == "UP")
            downs = downs & (b == "DOWN")
        combined[ups]   = "UP"
        combined[downs] = "DOWN"
        combined[~ups & ~downs] = "NEUTRAL"

    return combined.fillna("NEUTRAL")


# ======================================================================
# Fast vectorized signal detector
# ======================================================================
def detect_signals_vectorized(df: pd.DataFrame,
                               bias_series: pd.Series,
                               warmup: int = 60,
                               squeeze_only: bool = False) -> pd.DataFrame:
    """
    Scan tung nen de phat hien Pin Bar signal.
    Tra ve DataFrame chi cac hang co tin hieu (STRONG_BUY / STRONG_SELL).
    """
    bbu_c = df["bbu_c"].iloc[0] if "bbu_c" in df.columns else None
    bbl_c = df["bbl_c"].iloc[0] if "bbl_c" in df.columns else None
    bbm_c = df["bbm_c"].iloc[0] if "bbm_c" in df.columns else None
    rsi_c = "RSI"
    adx_c = next((c for c in df.columns if c.startswith("ADX_")), None)
    atr_c = "ATR"

    if not all([bbu_c, bbl_c, bbm_c]):
        return pd.DataFrame()

    signals = []

    for i in range(warmup, len(df)):
        row    = df.iloc[i]
        o, c, h, l = row["open"], row["close"], row["high"], row["low"]
        rng    = h - l
        if rng <= 0:
            continue

        rsi    = row.get(rsi_c)
        adx    = row.get(adx_c) if adx_c else None
        atr    = row.get(atr_c)
        vol    = row["volume"]
        vol_ma = row.get("vol_ma")
        bbu    = row.get(bbu_c)
        bbl    = row.get(bbl_c)
        bbm    = row.get(bbm_c)
        squeeze = bool(row.get("squeeze", False))

        if any(pd.isna(v) for v in [rsi, bbu, bbl, bbm, atr, vol_ma]):
            continue
        if vol_ma == 0:
            continue

        # Slope BBM (3 nen)
        if i < 3 or pd.isna(df[bbm_c].iloc[i-3]) or df[bbm_c].iloc[i-3] == 0:
            continue
        slope_pct = (bbm - df[bbm_c].iloc[i-3]) / df[bbm_c].iloc[i-3] * 100

        bias = bias_series.iloc[i] if i < len(bias_series) else "NEUTRAL"
        atr_dist = float(atr) * S["atr_sl_mult"]

        # ----- LONG (Bull Pin Bar) -----
        lower_wick = min(o, c) - l
        if (l <= bbl
                and lower_wick / rng >= S["pinbar_wick_ratio"]
                and bias != "DOWN"
                and slope_pct >= S["slope_long_min"]
                and (rsi is None or rsi <= S["rsi_long_max"])
                and (adx is None or adx <= S["adx_max"])
                and vol >= vol_ma * S["volume_spike_mult"]):

            sl_cand = min(l, c - atr_dist) * 0.999
            sl_dist = c - sl_cand
            if sl_dist > 0 and (not squeeze_only or squeeze):
                rr      = S["rr_ratio"]
                tp      = c + sl_dist * rr
                sl_pct  = sl_dist / c * 100
                tp_pct  = sl_dist * rr / c * 100
                signals.append({
                    "i": i, "ts": df.index[i],
                    "direction": "LONG",
                    "entry": float(c), "sl": float(sl_cand), "tp": float(tp),
                    "sl_pct": sl_pct, "tp_pct": tp_pct,
                    "squeeze": squeeze,
                })
                continue  # 1 nen = 1 tin hieu toi da

        # ----- SHORT (Bear Pin Bar) -----
        upper_wick = h - max(o, c)
        if (h >= bbu
                and upper_wick / rng >= S["pinbar_wick_ratio"]
                and bias != "UP"
                and slope_pct <= S["slope_short_max"]
                and (rsi is None or rsi >= S["rsi_short_min"])
                and (adx is None or adx <= S["adx_max"])
                and vol >= vol_ma * S["volume_spike_mult"]):

            sl_cand = max(h, c + atr_dist) * 1.001
            sl_dist = sl_cand - c
            if sl_dist > 0 and (not squeeze_only or squeeze):
                rr      = S["rr_ratio"]
                tp      = c - sl_dist * rr
                sl_pct  = sl_dist / c * 100
                tp_pct  = sl_dist * rr / c * 100
                signals.append({
                    "i": i, "ts": df.index[i],
                    "direction": "SHORT",
                    "entry": float(c), "sl": float(sl_cand), "tp": float(tp),
                    "sl_pct": sl_pct, "tp_pct": tp_pct,
                    "squeeze": squeeze,
                })

    return pd.DataFrame(signals) if signals else pd.DataFrame()


# ======================================================================
# Core backtest (su dung pre-computed signals)
# ======================================================================
def backtest_symbol(symbol: str, days: int, use_trend: bool,
                    trend_tfs: list[str],
                    squeeze_only: bool = False,
                    end_offset: int = 0) -> dict | None:

    print(f"\n  [{symbol}] Dang tai {days} ngay du lieu {PRIMARY_INTERVAL}...")
    df = fetch_all_klines(symbol, PRIMARY_INTERVAL, days=days, end_offset=end_offset)
    if df.empty or len(df) < 120:
        print(f"  [{symbol}] Khong du du lieu ({len(df)} nen). Bo qua.")
        return None
    print(f"  [{symbol}] {len(df):,} nen | "
          f"{df.index[0].strftime('%Y-%m-%d')} -> {df.index[-1].strftime('%Y-%m-%d')}")

    # Lay trend TFs
    htf_dfs = {}
    if use_trend:
        for itv in trend_tfs:
            print(f"  [{symbol}] Tai trend TF {itv}...")
            tdf = fetch_all_klines(symbol, itv, days=days, end_offset=end_offset)
            if not tdf.empty:
                htf_dfs[itv] = tdf

    # Pre-compute indicators (O(n))
    print(f"  [{symbol}] Tinh chi bao...")
    df_ind = compute_all_indicators(df)

    # HTF bias series
    bias_series = get_htf_bias_series(htf_dfs, df_ind.index) if use_trend else \
                  pd.Series("NEUTRAL", index=df_ind.index)

    # Phat hien tin hieu (O(n))
    print(f"  [{symbol}] Scan tin hieu...")
    sig_df = detect_signals_vectorized(df_ind, bias_series, squeeze_only=squeeze_only)
    if sig_df.empty:
        print(f"  [{symbol}] Khong co tin hieu nao.")
        return None
    print(f"  [{symbol}] Phat hien {len(sig_df)} tin hieu tiem nang. Chay backtest...")

    # Dict lookup O(1): { bar_index -> signal_row }
    # Neu 2 signal cung bar, giu LONG uu tien
    sig_map: dict[int, dict] = {}
    for _, sig_row in sig_df.iterrows():
        bi = int(sig_row["i"])
        if bi not in sig_map or sig_row["direction"] == "LONG":
            sig_map[bi] = sig_row.to_dict()

    # Khoi tao trang thai backtest
    balance       = INITIAL_BALANCE
    trades        = []
    details       = []
    position      = None
    peak          = balance
    max_dd        = 0.0
    squeeze_count = 0
    consec        = 0
    max_consec    = 0

    bars    = df_ind[["high", "low", "close"]].values  # numpy for speed
    idx_arr = df_ind.index

    for bar_i in range(60, len(df_ind)):
        h_b, l_b, c_b = bars[bar_i]

        # --- Quan ly lenh dang mo ---
        if position is not None:
            is_long = position["long"]
            hit_tp  = h_b >= position["tp"] if is_long else l_b <= position["tp"]
            hit_sl  = l_b <= position["sl"] if is_long else h_b >= position["sl"]

            exit_price = exit_type = None
            if hit_sl:
                exit_price, exit_type = position["sl"], "SL"
            elif hit_tp:
                exit_price, exit_type = position["tp"], "TP"

            if exit_price is not None:
                slip_mult = (1 - SLIPPAGE_RATE) if is_long else (1 + SLIPPAGE_RATE)
                exit_price *= slip_mult
                roe      = ((exit_price - position["entry"]) if is_long
                            else (position["entry"] - exit_price)) / position["entry"]
                notional = position["margin"] * LEVERAGE
                pnl      = notional * roe - notional * FEE_RATE * 2
                balance += pnl
                peak     = max(peak, balance)
                max_dd   = max(max_dd, (peak - balance) / peak * 100 if peak else 0)

                if pnl > 0:
                    consec = 0
                else:
                    consec += 1
                    max_consec = max(max_consec, consec)

                trades.append(pnl)
                ts_str = idx_arr[bar_i].strftime("%Y-%m-%d %H:%M")
                details.append({
                    "ts": ts_str, "symbol": symbol,
                    "direction": "LONG" if is_long else "SHORT",
                    "entry": round(position["entry"], 6),
                    "sl":    round(position["sl"], 6),
                    "tp":    round(position["tp"], 6),
                    "exit":  round(exit_price, 6),
                    "exit_type": exit_type,
                    "pnl":   round(pnl, 4),
                    "balance": round(balance, 4),
                    "squeeze": position.get("squeeze", False),
                })
                position = None
                # Sau khi dong lenh, KHONG mo lenh moi tren cung nen nay
            continue

        # --- Mo lenh moi neu co tin hieu tai bar nay ---
        if bar_i in sig_map:
            sig = sig_map[bar_i]
            sl_pct = sig["sl_pct"]
            if sl_pct > 0:
                max_loss = balance * (RISK_PER_TRADE_PCT / 100)
                margin   = min(max_loss / (LEVERAGE * sl_pct / 100), balance * 0.95)
                is_long  = sig["direction"] == "LONG"
                slip_e   = 1 + SLIPPAGE_RATE if is_long else 1 - SLIPPAGE_RATE
                position = {
                    "long":    is_long,
                    "entry":   sig["entry"] * slip_e,
                    "sl":      sig["sl"],
                    "tp":      sig["tp"],
                    "margin":  margin,
                    "squeeze": sig.get("squeeze", False),
                }
                if sig.get("squeeze"):
                    squeeze_count += 1

    if not trades:
        return None

    wins   = [t for t in trades if t > 0]
    losses = [t for t in trades if t <= 0]
    pf     = sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else float("inf")
    return {
        "symbol":           symbol,
        "candles":          len(df_ind),
        "days":             days,
        "end_offset":       end_offset,
        "period":           f"{df_ind.index[0].strftime('%Y-%m-%d')} -> {df_ind.index[-1].strftime('%Y-%m-%d')}",
        "trades":           len(trades),
        "wins":             len(wins),
        "losses":           len(losses),
        "win_rate":         len(wins) / len(trades) * 100,
        "profit_factor":    pf,
        "final_balance":    balance,
        "return_pct":       (balance - INITIAL_BALANCE) / INITIAL_BALANCE * 100,
        "max_drawdown_pct": max_dd,
        "avg_win":          sum(wins) / len(wins) if wins else 0,
        "avg_loss":         sum(losses) / len(losses) if losses else 0,
        "squeeze_signals":  squeeze_count,
        "max_consec_loss":  max_consec,
        "trade_details":    details,
    }


# ======================================================================
# Reporting
# ======================================================================
def print_result(r: dict):
    pf   = r["profit_factor"]
    pf_s = f"{pf:.2f}" if pf != float("inf") else "INF"
    sign = "+" if r["return_pct"] >= 0 else ""
    period = r.get("period", "")
    print("-" * 65)
    print(f"  {r['symbol']}  ({r['candles']:,} nen | {r['days']}d | {PRIMARY_INTERVAL} | {period})")
    print("-" * 65)
    print(f"  Lenh: {r['trades']:>4}  W{r['wins']}/L{r['losses']}  "
          f"WR:{r['win_rate']:.1f}%  PF:{pf_s}")
    print(f"  AvgW: ${r['avg_win']:>8.3f}  AvgL: ${r['avg_loss']:>8.3f}")
    print(f"  Squeeze: {r['squeeze_signals']}/{r['trades']}  MaxConsec: {r['max_consec_loss']}")
    print(f"  Balance: ${INITIAL_BALANCE:.2f} -> ${r['final_balance']:.2f}  "
          f"({sign}{r['return_pct']:.1f}%)  MaxDD:{r['max_drawdown_pct']:.1f}%")


def print_portfolio(results: list[dict]):
    all_pnl = [d["pnl"] for r in results for d in r["trade_details"]]
    wins_p  = [p for p in all_pnl if p > 0]
    loss_p  = [p for p in all_pnl if p <= 0]
    pf      = sum(wins_p) / abs(sum(loss_p)) if loss_p and sum(loss_p) != 0 else float("inf")
    pf_s    = f"{pf:.2f}" if pf != float("inf") else "INF"
    tt      = sum(r["trades"] for r in results)
    tw      = sum(r["wins"]   for r in results)
    tl      = sum(r["losses"] for r in results)

    print("\n" + "=" * 65)
    print(f"  PORTFOLIO ({len(results)} symbols | {results[0]['days']} ngay | {PRIMARY_INTERVAL})")
    print("=" * 65)
    print(f"  Tong lenh: {tt}  (W{tw}/L{tl})  WR:{tw/tt*100:.1f}%  PF:{pf_s}")
    print(f"  Total PnL: ${sum(all_pnl):>+.2f}")
    print()

    ranked = sorted(results,
                    key=lambda r: (r["profit_factor"] if r["profit_factor"] != float("inf") else 999),
                    reverse=True)
    print(f"  {'#':<3} {'Symbol':<14} {'Lenh':>5} {'WR':>6} {'PF':>5} "
          f"{'Return':>8} {'DD':>6}")
    print("  " + "-" * 52)
    for idx, r in enumerate(ranked, 1):
        pf_s2 = f"{r['profit_factor']:.2f}" if r["profit_factor"] != float("inf") else "INF"
        sign  = "+" if r["return_pct"] >= 0 else ""
        mark  = " <<" if idx == 1 else (" vv" if idx == len(ranked) else "")
        print(f"  {idx:<3} {r['symbol']:<14} {r['trades']:>5} "
              f"{r['win_rate']:>5.1f}% {pf_s2:>5} "
              f"{sign}{r['return_pct']:>6.1f}% {r['max_drawdown_pct']:>5.1f}%{mark}")
    print("=" * 65)


def export_csv(results: list[dict]) -> str:
    ts_s = datetime.now().strftime("%Y%m%d_%H%M%S")
    path = os.path.join(".", f"backtest_long_{ts_s}.csv")
    fields = ["ts","symbol","direction","entry","sl","tp",
              "exit","exit_type","pnl","balance","squeeze"]
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        for r in results:
            for row in r["trade_details"]:
                w.writerow(row)
    total = sum(len(r["trade_details"]) for r in results)
    print(f"\n  [CSV] {total} lenh -> {path}")
    return path


# ======================================================================
# Main
# ======================================================================
def main():
    import requests as req
    parser = argparse.ArgumentParser()
    parser.add_argument("--days",      type=int,   default=180)
    parser.add_argument("--min-vol",   type=float, default=50.0)
    parser.add_argument("--max-pairs", type=int,   default=30)
    parser.add_argument("--tf",        type=str,   default=None)
    parser.add_argument("--no-trend",     action="store_true")
    parser.add_argument("--no-csv",       action="store_true")
    parser.add_argument("--squeeze-only", action="store_true",
                        help="Chi lay tin hieu khi BB dang trong squeeze")
    parser.add_argument("--end-offset",   type=int, default=0,
                        help="Dich lui diem ket thuc N ngay (walk-forward). Vd: 365 = test nam truoc")
    parser.add_argument("--atr-mult",     type=float, default=None,
                        help="Override atr_sl_mult (param sensitivity test)")
    parser.add_argument("--rr",           type=float, default=None,
                        help="Override rr_ratio (param sensitivity test)")
    parser.add_argument("--label",        type=str, default="",
                        help="Label hien thi trong ket qua (vd: 'Year1', 'Year2')")
    parser.add_argument("--symbols",      type=str, nargs="+", default=None,
                        help="Danh sach symbols cu the (bypass vol filter). Vd: XRPUSDT ETHUSDT")
    args, _ = parser.parse_known_args()

    use_trend    = not args.no_trend
    squeeze_only = getattr(args, "squeeze_only", False)
    end_offset   = getattr(args, "end_offset", 0)
    label        = getattr(args, "label", "")
    trend_tfs    = ["1h", "4h"] if PRIMARY_INTERVAL in ("1m","5m","15m") else ["4h","1d"]

    # Override params neu co
    if getattr(args, "atr_mult", None):
        S["atr_sl_mult"] = args.atr_mult
    if getattr(args, "rr", None):
        S["rr_ratio"] = args.rr

    print("=" * 65)
    lbl = f" [{label}]" if label else ""
    print(f"  LONG BACKTEST{lbl} | tf={PRIMARY_INTERVAL} | {args.days}d | lev=x{int(LEVERAGE)}")
    if end_offset:
        from datetime import timedelta
        end_dt   = datetime.now() - timedelta(days=end_offset)
        start_dt = end_dt - timedelta(days=args.days)
        print(f"  Period: {start_dt.strftime('%Y-%m-%d')} -> {end_dt.strftime('%Y-%m-%d')}")
    print(f"  MinVol={args.min_vol:.0f}M$ | trend={use_trend} ({','.join(trend_tfs)})")
    print(f"  RR={S['rr_ratio']} | RSI<={S['rsi_long_max']}/{S['rsi_short_min']}>= "
          f"| Pinbar>={S['pinbar_wick_ratio']} | SqzOnly={squeeze_only}")
    print(f"  Fee={FEE_RATE*100:.3f}%x2 | Slip={SLIPPAGE_RATE*100:.3f}%x2 "
          f"| TotalCost={( FEE_RATE + SLIPPAGE_RATE)*200:.3f}%/trade")
    print(f"  Start: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print("=" * 65)

    custom_symbols = getattr(args, "symbols", None)
    if custom_symbols:
        # Mode: danh sach symbols cu the (spike scanner, whitelist testing)
        symbols = [s.upper() for s in custom_symbols][: args.max_pairs]
        print(f"\n  [Custom] {len(symbols)} symbols: {', '.join(symbols)}")
    else:
        symbols = get_high_vol_pairs(min_vol_m=args.min_vol)
        if not symbols:
            print("  Khong tim duoc pair. Thoat.")
            return
        symbols = symbols[: args.max_pairs]
    print(f"\n  => Chay backtest {len(symbols)} pairs...\n")

    results = []
    t0 = time.time()
    for idx, sym in enumerate(symbols, 1):
        elapsed = time.time() - t0
        eta_s   = (elapsed / idx * (len(symbols) - idx)) if idx > 1 else 0
        eta_m   = eta_s / 60
        print(f"\n[{idx}/{len(symbols)}] {sym}  (Elapsed:{elapsed/60:.1f}m  ETA:{eta_m:.1f}m)")
        r = backtest_symbol(sym, args.days, use_trend, trend_tfs,
                             squeeze_only=squeeze_only,
                             end_offset=end_offset)
        if r:
            print_result(r)
            results.append(r)

    if not results:
        print("\n  Khong co ket qua.")
        return

    print_portfolio(results)

    if not args.no_csv:
        export_csv(results)

    elapsed_total = (time.time() - t0) / 60
    print(f"\n  Tong thoi gian: {elapsed_total:.1f} phut")
    print(f"  [!] Backtest KHONG dam bao loi nhuan tuong lai. DYOR!")


if __name__ == "__main__":
    main()
