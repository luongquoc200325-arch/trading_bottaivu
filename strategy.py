"""
Chien luoc giao dich - HAM THUAN (pure functions) tren DataFrame.

Tach rieng khoi I/O (scanner) de:
  - Backtest tren du lieu lich su ma khong goi mang.
  - Viet unit test de dang.

Chien luoc: Pin Bar reversal tai bien Bollinger Band, co loc bang
RSI / ADX / Volume / BB Squeeze va loc xu huong da khung (multi-timeframe).
SL dat theo MAX(rau pinbar, ATR*mult) -> TP = rui ro * R:R.

IMPROVEMENTS v2:
- BB Squeeze detection (width < avg_width * threshold) tang chat luong signal
- Relaxed RSI filter (45/55 thay vi 40/60) giu nhieu signal hon
- ATR multiplier tang len 1.2 de SL thuc te hon
- RR 2.5 (tang tu 2.0) de profit factor tot hon
- Volume spike multiplier giam tu 1.2 xuong 1.1 (nen dai co the vol thap hon)
- Loai bo lookback > 1 nen de tranh late entry
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import numpy as np
import pandas as pd

from config import STRATEGY


# ----------------------------------------------------------------------
# Indicators (pure pandas/numpy — no pandas_ta required)
# ----------------------------------------------------------------------
def _bbands(close: pd.Series, length: int, std_mult: float):
    ma  = close.rolling(length).mean()
    std = close.rolling(length).std(ddof=0)
    return ma + std_mult * std, ma, ma - std_mult * std


def _rsi(close: pd.Series, length: int) -> pd.Series:
    delta = close.diff()
    gain  = delta.clip(lower=0).ewm(alpha=1 / length, adjust=False).mean()
    loss  = (-delta.clip(upper=0)).ewm(alpha=1 / length, adjust=False).mean()
    rs    = gain / loss.replace(0, np.nan)
    return 100 - 100 / (1 + rs)


def _atr(df: pd.DataFrame, length: int) -> pd.Series:
    hl = df["high"] - df["low"]
    hc = (df["high"] - df["close"].shift()).abs()
    lc = (df["low"]  - df["close"].shift()).abs()
    tr = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    return tr.ewm(alpha=1 / length, adjust=False).mean()


def _adx(df: pd.DataFrame, length: int) -> pd.Series:
    up   = df["high"].diff()
    down = -df["low"].diff()
    pdm  = np.where((up > down) & (up > 0), up, 0.0)
    ndm  = np.where((down > up) & (down > 0), down, 0.0)
    hl   = df["high"] - df["low"]
    hc   = (df["high"] - df["close"].shift()).abs()
    lc   = (df["low"]  - df["close"].shift()).abs()
    tr   = pd.concat([hl, hc, lc], axis=1).max(axis=1)
    atr_s = tr.ewm(alpha=1 / length, adjust=False).mean()
    pdi   = pd.Series(pdm, index=df.index).ewm(alpha=1 / length, adjust=False).mean() / atr_s.replace(0, np.nan) * 100
    ndi   = pd.Series(ndm, index=df.index).ewm(alpha=1 / length, adjust=False).mean() / atr_s.replace(0, np.nan) * 100
    dx    = ((pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)) * 100
    return dx.ewm(alpha=1 / length, adjust=False).mean()


def compute_indicators(df: pd.DataFrame) -> pd.DataFrame:
    """Tinh tat ca chi bao can thiet, them cot vao df."""
    df = df.copy()
    s  = STRATEGY

    length   = s["bb_length"]
    std_mult = float(s["bb_std"])
    bbu, bbm, bbl = _bbands(df["close"], length, std_mult)
    df[f"BBU_{length}_{std_mult}"] = bbu
    df[f"BBM_{length}_{std_mult}"] = bbm
    df[f"BBL_{length}_{std_mult}"] = bbl

    rl = s["rsi_length"]
    df[f"RSI_{rl}"] = _rsi(df["close"], rl)

    al = s["adx_length"]
    df[f"ADX_{al}"] = _adx(df, al)

    atrl = s["atr_length"]
    df[f"ATR_{atrl}"] = _atr(df, atrl)

    el = s["trend_ema_length"]
    df[f"EMA_{el}"] = df["close"].ewm(span=el, adjust=False).mean()

    df["volume_ma"] = df["volume"].rolling(s["volume_ma_length"]).mean()
    return df


def _col(df: pd.DataFrame, prefix: str) -> Optional[str]:
    """Tim ten cot pandas-ta theo prefix."""
    for c in df.columns:
        if c.startswith(prefix):
            return c
    return None


# ----------------------------------------------------------------------
# BB Squeeze Detection
# ----------------------------------------------------------------------
def is_bb_squeeze(df: pd.DataFrame, bbu_col: str, bbl_col: str, bbm_col: str,
                  lookback: int = 20, threshold: float = 0.85) -> bool:
    """
    Kiem tra Bollinger Band dang squeeze (co hep lai).
    Squeeze = BB width hien tai < trung binh BB width lookback * threshold.
    Squeeze bao hieu gia sap bung no manh - tin hieu co chat luong cao hon.
    """
    if len(df) < lookback + 5:
        return False
    mid = df[bbm_col]
    if mid.iloc[-1] == 0 or mid.isna().iloc[-1]:
        return False
    widths = (df[bbu_col] - df[bbl_col]) / mid
    current = widths.iloc[-1]
    avg = widths.iloc[-(lookback + 5):-1].mean()
    if pd.isna(current) or pd.isna(avg) or avg == 0:
        return False
    return current < avg * threshold


# ----------------------------------------------------------------------
# Pin Bar detection
# ----------------------------------------------------------------------
def is_bull_pinbar(row, bb_lower: float) -> bool:
    o, c, h, l = row["open"], row["close"], row["high"], row["low"]
    rng = h - l
    if rng <= 0:
        return False
    lower_wick = min(o, c) - l
    return (l <= bb_lower) and (lower_wick / rng >= STRATEGY["pinbar_wick_ratio"])


def is_bear_pinbar(row, bb_upper: float) -> bool:
    o, c, h, l = row["open"], row["close"], row["high"], row["low"]
    rng = h - l
    if rng <= 0:
        return False
    upper_wick = h - max(o, c)
    return (h >= bb_upper) and (upper_wick / rng >= STRATEGY["pinbar_wick_ratio"])


# ----------------------------------------------------------------------
# Trend bias tu mot khung lon
# ----------------------------------------------------------------------
def trend_bias(df: pd.DataFrame) -> str:
    """UP/DOWN/NEUTRAL dua tren gia so voi EMA tren khung da cho."""
    df = compute_indicators(df)
    ema_col = _col(df, f"EMA_{STRATEGY['trend_ema_length']}")
    if ema_col is None or len(df) < 2:
        return "NEUTRAL"
    last = df.iloc[-1]
    ema = last[ema_col]
    if pd.isna(ema):
        return "NEUTRAL"
    if last["close"] > ema:
        return "UP"
    if last["close"] < ema:
        return "DOWN"
    return "NEUTRAL"


def combine_bias(biases: list[str]) -> str:
    """
    Gop bias nhieu khung.
    - 1 khung: theo nguyen ket qua
    - 2 khung: phai dong thuan hoan toan (tranh mau thuan)
    - 3+ khung: da so thang (>= 2/3)
    Ket qua NEUTRAL khi khong ro rang.
    """
    if not biases:
        return "NEUTRAL"
    ups = biases.count("UP")
    downs = biases.count("DOWN")
    total = len(biases)
    # 1 khung -> theo nguyen
    if total == 1:
        return biases[0]
    # 2 khung -> phai dong thuan
    if total == 2:
        if ups == 2:
            return "UP"
        if downs == 2:
            return "DOWN"
        return "NEUTRAL"
    # 3+ khung -> da so
    if ups > total / 2:
        return "UP"
    if downs > total / 2:
        return "DOWN"
    return "NEUTRAL"


# ----------------------------------------------------------------------
# Signal
# ----------------------------------------------------------------------
@dataclass
class Signal:
    recommendation: str = "NEUTRAL"      # STRONG_BUY | STRONG_SELL | NEUTRAL
    is_long: bool = False
    is_short: bool = False
    entry_price: Optional[float] = None
    sl_price: Optional[float] = None
    tp_price: Optional[float] = None
    sl_pct: Optional[float] = None
    tp_pct: Optional[float] = None
    # snapshot chi bao (de hien thi / log)
    rsi: Optional[float] = None
    adx: Optional[float] = None
    atr: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    volume: Optional[float] = None
    volume_ma: Optional[float] = None
    squeeze: bool = False
    reason: str = ""


def _passes_long_filters(rsi, adx, volume, volume_ma) -> tuple[bool, str]:
    s = STRATEGY
    if rsi is not None and rsi > s["rsi_long_max"]:
        return False, f"RSI {rsi:.1f} > {s['rsi_long_max']} (chua qua ban)"
    if adx is not None and adx > s["adx_max"]:
        return False, f"ADX {adx:.1f} > {s['adx_max']} (trend qua manh)"
    if volume_ma and volume and volume < volume_ma * s["volume_spike_mult"]:
        return False, f"Volume {volume:.0f} < MA*{s['volume_spike_mult']} ({volume_ma * s['volume_spike_mult']:.0f})"
    return True, ""


def _passes_short_filters(rsi, adx, volume, volume_ma) -> tuple[bool, str]:
    s = STRATEGY
    if rsi is not None and rsi < s["rsi_short_min"]:
        return False, f"RSI {rsi:.1f} < {s['rsi_short_min']} (chua qua mua)"
    if adx is not None and adx > s["adx_max"]:
        return False, f"ADX {adx:.1f} > {s['adx_max']} (trend qua manh)"
    if volume_ma and volume and volume < volume_ma * s["volume_spike_mult"]:
        return False, f"Volume {volume:.0f} < MA*{s['volume_spike_mult']} ({volume_ma * s['volume_spike_mult']:.0f})"
    return True, ""


def evaluate(df: pd.DataFrame, htf_bias: str = "NEUTRAL") -> Signal:
    """
    Danh gia tin hieu tren cay nen MOI NHAT cua df.

    Args:
        df: DataFrame nen (da hoac chua tinh chi bao deu duoc).
        htf_bias: UP/DOWN/NEUTRAL tu cac khung lon. Chi cho LONG khi bias != DOWN,
                  chi cho SHORT khi bias != UP.
    """
    s = STRATEGY
    if df is None or len(df) < max(s["bb_length"], s["adx_length"]) + 5:
        return Signal(reason="Khong du nen")

    df = compute_indicators(df)
    bbl_c, bbm_c, bbu_c = _col(df, "BBL"), _col(df, "BBM"), _col(df, "BBU")
    rsi_c, adx_c, atr_c = _col(df, "RSI"), _col(df, "ADX"), _col(df, "ATR")
    if not all([bbl_c, bbm_c, bbu_c]):
        return Signal(reason="Thieu Bollinger Bands")

    last = df.iloc[-1]
    close = last["close"]
    rsi = last.get(rsi_c) if rsi_c else None
    adx = last.get(adx_c) if adx_c else None
    atr = last.get(atr_c) if atr_c else None
    vol = last["volume"]
    vol_ma = last.get("volume_ma")

    # Kiem tra BB Squeeze
    squeeze = is_bb_squeeze(df, bbu_c, bbl_c, bbm_c,
                            lookback=s.get("squeeze_lookback", 20),
                            threshold=s.get("squeeze_threshold", 0.85))

    sig = Signal(
        rsi=_nan(rsi), adx=_nan(adx), atr=_nan(atr),
        bb_upper=_nan(last[bbu_c]), bb_middle=_nan(last[bbm_c]), bb_lower=_nan(last[bbl_c]),
        volume=_nan(vol), volume_ma=_nan(vol_ma),
        squeeze=squeeze,
    )

    # Do doc BBM qua 3 nen (%)
    if pd.isna(last[bbm_c]) or pd.isna(df[bbm_c].iloc[-4]) or df[bbm_c].iloc[-4] == 0:
        return sig
    slope_pct = (last[bbm_c] - df[bbm_c].iloc[-4]) / df[bbm_c].iloc[-4] * 100

    atr_dist = (atr * s["atr_sl_mult"]) if (atr is not None and not pd.isna(atr)) else 0.0

    # Quet cac nen gan nhat tim pinbar
    for i in range(-1, -(s["lookback_candles"] + 1), -1):
        row = df.iloc[i]
        bbl, bbu = row[bbl_c], row[bbu_c]
        if pd.isna(bbl) or pd.isna(bbu):
            continue

        # ---------- LONG ----------
        if is_bull_pinbar(row, bbl):
            if htf_bias == "DOWN":
                return Signal(reason="HTF bias DOWN, bo qua LONG", **_snap(sig))
            if slope_pct < s["slope_long_min"]:
                return Signal(reason=f"Slope {slope_pct:.3f}% < {s['slope_long_min']}%, bo qua LONG", **_snap(sig))
            ok, why = _passes_long_filters(rsi, adx, vol, vol_ma)
            if not ok:
                return Signal(reason=why, **_snap(sig))
            if i < -1:
                # pinbar da hinh thanh -> can xac nhan nen hien tai xanh va gia khong pha low
                if not (last["close"] > last["open"]):
                    continue
                if df["low"].iloc[i + 1:].min() < row["low"]:
                    continue
            sl_cand = min(row["low"], close - atr_dist) * 0.999
            sl_dist = close - sl_cand
            if sl_dist <= 0:
                continue
            reason = f"Bull pinbar @ BB lower{' [SQUEEZE]' if squeeze else ''}"
            return _build(sig, True, close, sl_cand, sl_dist, reason)

        # ---------- SHORT ----------
        if is_bear_pinbar(row, bbu):
            if htf_bias == "UP":
                return Signal(reason="HTF bias UP, bo qua SHORT", **_snap(sig))
            if slope_pct > s["slope_short_max"]:
                return Signal(reason=f"Slope {slope_pct:.3f}% > {s['slope_short_max']}%, bo qua SHORT", **_snap(sig))
            ok, why = _passes_short_filters(rsi, adx, vol, vol_ma)
            if not ok:
                return Signal(reason=why, **_snap(sig))
            if i < -1:
                if not (last["close"] < last["open"]):
                    continue
                if df["high"].iloc[i + 1:].max() > row["high"]:
                    continue
            sl_cand = max(row["high"], close + atr_dist) * 1.001
            sl_dist = sl_cand - close
            if sl_dist <= 0:
                continue
            reason = f"Bear pinbar @ BB upper{' [SQUEEZE]' if squeeze else ''}"
            return _build(sig, False, close, sl_cand, sl_dist, reason)

    sig.reason = "Khong co pinbar phu hop"
    return sig


# ----------------------------------------------------------------------
# helpers
# ----------------------------------------------------------------------
def _nan(v):
    if v is None:
        return None
    return None if pd.isna(v) else float(v)


def _snap(sig: Signal) -> dict:
    """Lay snapshot chi bao tu sig de tao Signal moi giu nguyen so lieu."""
    return dict(
        rsi=sig.rsi, adx=sig.adx, atr=sig.atr,
        bb_upper=sig.bb_upper, bb_middle=sig.bb_middle, bb_lower=sig.bb_lower,
        volume=sig.volume, volume_ma=sig.volume_ma, squeeze=sig.squeeze,
    )


def _build(base: Signal, is_long: bool, entry: float, sl: float, sl_dist: float, reason: str) -> Signal:
    rr = STRATEGY["rr_ratio"]
    tp = entry + sl_dist * rr if is_long else entry - sl_dist * rr
    return Signal(
        recommendation="STRONG_BUY" if is_long else "STRONG_SELL",
        is_long=is_long,
        is_short=not is_long,
        entry_price=entry,
        sl_price=sl,
        tp_price=tp,
        sl_pct=sl_dist / entry * 100,
        tp_pct=sl_dist * rr / entry * 100,
        reason=reason,
        **_snap(base),
    )
