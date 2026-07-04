"""
Data models cho Crypto Trading Bot.
Da bo AIInsight / MarketOverview (khong con dung sau khi loai bo AI).
Da bo cac field trung lap (bb_mid vs bb_middle) va field khong bao gio duoc tinh.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class TokenAnalysis:
    """Ket qua phan tich ky thuat + setup lenh cho mot token tai mot khung."""

    symbol: str
    exchange: str
    interval: str
    timestamp: datetime = field(default_factory=datetime.now)

    # Recommendation
    recommendation: str = "NEUTRAL"  # STRONG_BUY | STRONG_SELL | NEUTRAL
    is_bullish_pinbar: bool = False
    is_bearish_pinbar: bool = False

    # Gia / chi bao (chi giu nhung gi thuc su duoc tinh)
    close_price: Optional[float] = None
    volume: Optional[float] = None
    volume_ma: Optional[float] = None
    bb_upper: Optional[float] = None
    bb_middle: Optional[float] = None
    bb_lower: Optional[float] = None
    rsi: Optional[float] = None
    adx: Optional[float] = None
    atr: Optional[float] = None
    trend_bias: str = "NEUTRAL"  # UP | DOWN | NEUTRAL (tu cac khung lon)

    # Trade setup
    entry_price: Optional[float] = None
    sl_price: Optional[float] = None
    tp_price: Optional[float] = None
    sl_pct: Optional[float] = None
    tp_pct: Optional[float] = None

    # Sizing (gan o tang trading engine)
    margin: float = 0.0

    @property
    def has_signal(self) -> bool:
        return self.recommendation in ("STRONG_BUY", "STRONG_SELL")

    @property
    def is_long(self) -> bool:
        return self.recommendation == "STRONG_BUY"


@dataclass
class Position:
    """Mot lenh paper trading dang mo (luu duoc ra JSON)."""

    symbol: str
    interval: str
    is_long: bool
    entry_price: float
    sl_price: float
    tp_price: float
    sl_pct: float
    tp_pct: float
    margin: float
    leverage: float
    opened_at: str = ""          # ISO string (de serialize)
    message_id: Optional[int] = None

    def to_dict(self) -> dict:
        return self.__dict__.copy()

    @classmethod
    def from_dict(cls, d: dict) -> "Position":
        return cls(**d)
