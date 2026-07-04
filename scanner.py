"""
Scanner Module (OKX REST).
Lay nen tu OKX Perpetual Futures, goi strategy.py de sinh tin hieu.
Dung OKX thay Binance vi server AWS US-East bi Binance geo-block (451).
"""

import time

import requests
import pandas as pd

import strategy
from models import TokenAnalysis
from config import (
    TOKEN_WATCHLIST,
    PRIMARY_INTERVAL,
    TREND_INTERVALS,
)
from utils import logger

OKX_BASE = "https://www.okx.com"
OKX_KLINES = f"{OKX_BASE}/api/v5/market/candles"

# Interval mapping: Binance format -> OKX format
INTERVAL_MAP = {
    "1m": "1m", "3m": "3m", "5m": "5m",
    "15m": "15m", "30m": "30m",
    "1h": "1H", "2h": "2H", "4h": "4H",
    "6h": "6H", "12h": "12H",
    "1d": "1D", "1w": "1W",
}


def _to_okx_symbol(symbol: str) -> str:
    """Chuyen doi symbol Binance sang OKX Perpetual Futures.
    Vi du: XRPUSDT -> XRP-USDT-SWAP
    """
    sym = symbol.upper().replace(".P", "")
    if sym.endswith("USDT"):
        base = sym[:-4]
        return f"{base}-USDT-SWAP"
    if sym.endswith("BUSD"):
        base = sym[:-4]
        return f"{base}-USDT-SWAP"
    return sym


def _to_okx_interval(interval: str) -> str:
    return INTERVAL_MAP.get(interval.lower(), interval)


class BinanceScanner:
    """Quet du lieu nen tu OKX va sinh tin hieu.
    Giu ten class BinanceScanner de khong phai doi main.py / trading.py.
    """

    def __init__(self, max_retries: int = 3):
        self.max_retries = max_retries

    # ------------------------------------------------------------------
    def fetch_klines(self, symbol: str, interval: str, limit: int = 250) -> pd.DataFrame:
        """Lay nen tu OKX Perpetual Futures. Co retry."""
        okx_sym = _to_okx_symbol(symbol)
        okx_itv = _to_okx_interval(interval)
        # OKX max 300 candles per request
        okx_limit = min(limit, 300)

        params = {
            "instId": okx_sym,
            "bar":    okx_itv,
            "limit":  str(okx_limit),
        }

        last_err = None
        for attempt in range(self.max_retries):
            try:
                resp = requests.get(OKX_KLINES, params=params, timeout=10)
                resp.raise_for_status()
                body = resp.json()

                if body.get("code") != "0":
                    raise ValueError(f"OKX error: {body.get('msg')} (instId={okx_sym})")

                rows = body.get("data", [])
                if not rows:
                    logger.warning(f"{symbol} ({okx_sym}): OKX tra ve 0 nen")
                    return pd.DataFrame()

                # OKX tra ve descending (moi nhat truoc) -> reverse
                rows = list(reversed(rows))

                # Fields: [ts, open, high, low, close, vol_base, vol_quote, vol_usd, confirm]
                df = pd.DataFrame(rows, columns=[
                    "timestamp", "open", "high", "low", "close",
                    "volume",           # vol_base (contracts / base asset)
                    "quote_volume",     # vol in base currency
                    "vol_usd",
                    "confirm",
                ])
                for col in ["open", "high", "low", "close", "volume", "quote_volume"]:
                    df[col] = pd.to_numeric(df[col], errors="coerce")
                df["datetime"] = pd.to_datetime(df["timestamp"].astype("int64"), unit="ms")
                df.set_index("datetime", inplace=True)
                return df

            except Exception as e:
                last_err = e
                wait = (attempt + 1) * 2
                logger.warning(
                    f"Fetch {symbol}({okx_sym}) {interval} loi ({attempt+1}/{self.max_retries}): {e}. Doi {wait}s"
                )
                time.sleep(wait)

        logger.error(f"Khong lay duoc nen {symbol} {interval}: {last_err}")
        return pd.DataFrame()

    # ------------------------------------------------------------------
    def get_trend_bias(self, symbol: str) -> str:
        """Tinh bias xu huong tu cac khung lon (TREND_INTERVALS)."""
        biases = []
        for itv in TREND_INTERVALS:
            df = self.fetch_klines(symbol, itv, limit=120)
            if not df.empty:
                biases.append(strategy.trend_bias(df))
        return strategy.combine_bias(biases)

    # ------------------------------------------------------------------
    def scan_token(self, symbol: str, exchange: str = "OKX",
                   interval_key: str = None, use_trend_filter: bool = True) -> TokenAnalysis | None:
        """Quet 1 token tren khung chinh, ap dung loc xu huong da khung."""
        interval_key = interval_key or PRIMARY_INTERVAL

        df = self.fetch_klines(symbol, interval_key, limit=250)
        if df.empty:
            return None

        htf_bias = self.get_trend_bias(symbol) if use_trend_filter else "NEUTRAL"

        try:
            sig = strategy.evaluate(df, htf_bias=htf_bias)
        except Exception as e:
            logger.error(f"Loi tinh chi bao {symbol}: {e}")
            return None

        ta_obj = TokenAnalysis(
            symbol=symbol,
            exchange="OKX",
            interval=interval_key,
            recommendation=sig.recommendation,
            is_bullish_pinbar=sig.is_long,
            is_bearish_pinbar=sig.is_short,
            close_price=float(df.iloc[-1]["close"]),
            volume=sig.volume,
            volume_ma=sig.volume_ma,
            bb_upper=sig.bb_upper,
            bb_middle=sig.bb_middle,
            bb_lower=sig.bb_lower,
            rsi=sig.rsi,
            adx=sig.adx,
            atr=sig.atr,
            trend_bias=htf_bias,
            entry_price=sig.entry_price,
            sl_price=sig.sl_price,
            tp_price=sig.tp_price,
            sl_pct=sig.sl_pct,
            tp_pct=sig.tp_pct,
        )
        return ta_obj

    # ------------------------------------------------------------------
    def scan_all_tokens(self, interval_key: str = None) -> list[TokenAnalysis]:
        results = []
        for symbol, exchange in TOKEN_WATCHLIST:
            analysis = self.scan_token(symbol, exchange, interval_key)
            if analysis is not None:
                results.append(analysis)
        return results

    def filter_signals(self, analyses: list[TokenAnalysis]) -> list[TokenAnalysis]:
        filtered = [a for a in analyses if a.has_signal]
        if filtered:
            logger.info(
                f"Tim thay {len(filtered)} tin hieu: "
                + ", ".join(f"{a.symbol}({a.recommendation})" for a in filtered)
            )
        return filtered
