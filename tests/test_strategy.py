"""
Unit tests cho strategy.py (logic thuan, khong goi mang).
Chay:  pytest -q
"""

import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import strategy  # noqa: E402
from strategy import is_bull_pinbar, is_bear_pinbar, combine_bias, evaluate  # noqa: E402


def _row(o, h, l, c):
    return pd.Series({"open": o, "high": h, "low": l, "close": c})


# ---------------- Pin bar ----------------
def test_bull_pinbar_long_lower_wick():
    # rau duoi dai, than nho, low cham BB lower
    row = _row(o=100, h=101, l=90, c=100.5)  # range=11, lower_wick=min(100,100.5)-90=10
    assert is_bull_pinbar(row, bb_lower=90.5) is True


def test_bull_pinbar_rejects_small_wick():
    row = _row(o=100, h=105, l=99, c=104)  # rau duoi nho
    assert is_bull_pinbar(row, bb_lower=99) is False


def test_bear_pinbar_upper_wick():
    row = _row(o=100, h=110, l=99.5, c=100.5)  # rau tren dai
    assert is_bear_pinbar(row, bb_upper=109) is True


def test_pinbar_zero_range_safe():
    row = _row(o=100, h=100, l=100, c=100)
    assert is_bull_pinbar(row, 100) is False
    assert is_bear_pinbar(row, 100) is False


# ---------------- combine_bias ----------------
def test_combine_bias_consensus():
    assert combine_bias(["UP", "UP"]) == "UP"
    assert combine_bias(["DOWN", "DOWN"]) == "DOWN"
    assert combine_bias(["UP", "DOWN"]) == "NEUTRAL"
    assert combine_bias([]) == "NEUTRAL"


# ---------------- evaluate: SL/TP & R:R ----------------
def _make_df(n=120, base=100.0):
    """Tao df di ngang quanh base + 1 pinbar tang o nen cuoi."""
    idx = pd.date_range("2024-01-01", periods=n, freq="1min")
    rng = np.random.default_rng(42)
    closes = base + rng.normal(0, 0.2, n)
    df = pd.DataFrame({
        "open": closes, "high": closes + 0.3, "low": closes - 0.3,
        "close": closes, "volume": rng.uniform(900, 1100, n),
    }, index=idx)
    return df


def test_evaluate_returns_signal_object():
    df = _make_df()
    sig = evaluate(df, htf_bias="NEUTRAL")
    assert hasattr(sig, "recommendation")
    assert sig.recommendation in ("STRONG_BUY", "STRONG_SELL", "NEUTRAL")


def test_evaluate_not_enough_candles():
    df = _make_df(n=10)
    sig = evaluate(df)
    assert sig.recommendation == "NEUTRAL"


def test_rr_ratio_when_signal():
    """Neu co tin hieu, TP phai cach entry gap rr lan SL."""
    df = _make_df()
    # tao pinbar tang manh o nen cuoi: rau duoi dai, dong cua xanh, low pha day
    df.iloc[-1] = pd.Series({
        "open": 100.0, "high": 100.1, "low": 96.0, "close": 100.05,
        "volume": 5000.0,
    }, name=df.index[-1])
    sig = evaluate(df, htf_bias="UP")
    if sig.recommendation == "STRONG_BUY":
        risk = sig.entry_price - sig.sl_price
        reward = sig.tp_price - sig.entry_price
        assert reward > 0 and risk > 0
        assert abs(reward / risk - strategy.STRATEGY["rr_ratio"]) < 0.01
