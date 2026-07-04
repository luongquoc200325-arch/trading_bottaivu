# -*- coding: utf-8 -*-
"""
find_spikes.py  -  Volume spike scanner for Binance Futures
"""
import sys, io, requests, time, json
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

from datetime import datetime

TICKER_URL = "https://fapi.binance.com/fapi/v1/ticker/24hr"
KLINES_URL = "https://fapi.binance.com/fapi/v1/klines"
MIN_VOL_M  = float(sys.argv[1]) if len(sys.argv) > 1 else 20.0
TOP_N      = int(sys.argv[2]) if len(sys.argv) > 2 else 40

def safe_get(url, params=None, timeout=15):
    try:
        r = requests.get(url, params=params, timeout=timeout)
        r.raise_for_status()
        data = r.json()
        return data if isinstance(data, (list, dict)) else None
    except Exception as e:
        return None

def get_7d_avg_vol_m(symbol):
    data = safe_get(KLINES_URL, {"symbol": symbol, "interval": "1d", "limit": 8})
    if not data or not isinstance(data, list) or len(data) < 2:
        return 0
    vols = [float(d[7]) / 1e6 for d in data[:-1]]  # bỏ hôm nay, lấy 7 nến trước
    return sum(vols) / len(vols) if vols else 0

def main():
    print(f"\n{'='*65}")
    print(f"  VOLUME SPIKE SCANNER | MinVol=${MIN_VOL_M:.0f}M | Top {TOP_N}")
    print(f"  Time: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*65}\n")

    # Step 1: Lay tat ca ticker
    print("  Buoc 1: Lay ticker 24h...")
    raw = safe_get(TICKER_URL)
    if not raw:
        print("  [ERROR] Khong lay duoc ticker. Thoat.")
        return

    if isinstance(raw, dict):  # API returned error dict
        print(f"  [ERROR] API tra ve: {raw}")
        return

    # raw is a list of ticker dicts
    tickers = [t for t in raw
               if isinstance(t, dict)
               and t.get("symbol", "").endswith("USDT")
               and float(t.get("quoteVolume", 0)) / 1e6 >= MIN_VOL_M]

    print(f"  Tim thay {len(tickers)} pairs co vol > ${MIN_VOL_M:.0f}M\n")
    print(f"  Buoc 2: Tinh spike ratio (7d avg)...")

    results = []
    for i, t in enumerate(tickers, 1):
        sym = t["symbol"]
        vol24h_m = float(t["quoteVolume"]) / 1e6
        avg7d_m  = get_7d_avg_vol_m(sym)
        spike    = vol24h_m / avg7d_m if avg7d_m > 0 else 0
        chg_pct  = float(t.get("priceChangePercent", 0))
        high     = float(t.get("highPrice", 0))
        low      = float(t.get("lowPrice", 0))
        rng_pct  = (high - low) / low * 100 if low > 0 else 0

        results.append({
            "symbol": sym, "vol24h": vol24h_m, "avg7d": avg7d_m,
            "spike": spike, "chg": chg_pct, "range": rng_pct,
        })
        if i % 10 == 0:
            print(f"    {i}/{len(tickers)} done...")
        time.sleep(0.05)

    # Sort by spike ratio
    results.sort(key=lambda x: x["spike"], reverse=True)

    print(f"\n{'─'*72}")
    print(f"  {'#':>3}  {'Symbol':<16} {'Vol24h':>8} {'Avg7d':>8} {'Spike':>6} "
          f"{'Chg%':>7} {'Range%':>7}")
    print(f"{'─'*72}")

    spike_syms = []
    for i, r in enumerate(results):
        if r["spike"] < 1.5 or i >= TOP_N:
            break
        marker = " FIRE" if r["spike"] >= 3.0 else (" HOT" if r["spike"] >= 2.0 else "")
        print(f"  {i+1:>3}. {r['symbol']:<16} "
              f"${r['vol24h']:>6.0f}M  ${r['avg7d']:>6.0f}M  "
              f"{r['spike']:>5.1f}x  {r['chg']:>+6.1f}%  {r['range']:>6.1f}%"
              f"{marker}")
        spike_syms.append(r["symbol"])

    print(f"{'─'*72}")
    print(f"\n  Spike ratio: vol 24h hom nay / trung binh 7 ngay truoc")
    print(f"  FIRE >= 3x | HOT >= 2x\n")

    if spike_syms:
        print(f"  [{len(spike_syms)} symbols de backtest 15m]:")
        print(f"  {' '.join(spike_syms)}")
        print(f"\n  Lenh backtest goi y:")
        syms_arg = " ".join(spike_syms[:20])
        print(f"  python backtest_long.py --days 90 --tf 15m --no-csv --symbols {syms_arg}")

if __name__ == "__main__":
    main()
