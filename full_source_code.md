# 💻 Full Source Code: Crypto AI Agent

Tài liệu này chứa toàn bộ mã nguồn hoàn chỉnh của các tệp Python cốt lõi trong dự án **Crypto AI Agent**.

---

## 1. config.py (Cài đặt & Cấu hình)
```python
"""
Configuration cho Crypto AI Agent.
Chứa danh sách token watchlist, intervals, và các ngưỡng phân tích.
"""

import os
from dotenv import load_dotenv
from tradingview_ta import Interval
import requests

# Load environment variables
load_dotenv()

# ========================================
# API Keys & Credentials
# ========================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY", "")

# ========================================
# Scanner Settings
# ========================================
SCAN_INTERVAL_MINUTES = int(os.getenv("SCAN_INTERVAL_MINUTES", "15"))
SIGNAL_FILTER = os.getenv("SIGNAL_FILTER", "STRONG_ONLY")  # STRONG_ONLY | ALL_SIGNALS | CUSTOM_INDICATORS

# ========================================
# Token Watchlist
# ========================================
def get_dynamic_watchlist():
    # Top 15 market cap coins (static list)
    top_15_mcap = [
        "BTCUSDT", "ETHUSDT", "BNBUSDT", "SOLUSDT", "XRPUSDT", 
        "ADAUSDT", "DOGEUSDT", "1000SHIBUSDT", "AVAXUSDT", "DOTUSDT", 
        "LINKUSDT", "TRXUSDT", "NEARUSDT", "LTCUSDT", "POLUSDT"
    ]
    
    fallback_watchlist = [(f"{sym}.P", "BINANCE") for sym in top_15_mcap]
    watchlist = set(top_15_mcap)
    
    try:
        # 1. Fetch exchange info to filter for standard perpetual crypto symbols
        info_url = "https://fapi.binance.com/fapi/v1/exchangeInfo"
        response = requests.get(info_url, timeout=10)
        response.raise_for_status()
        exchange_info = response.json()
        
        crypto_symbols = set()
        for s in exchange_info.get('symbols', []):
            if (
                s.get('quoteAsset') == 'USDT' and 
                s.get('status') == 'TRADING' and 
                s.get('contractType') == 'PERPETUAL' and 
                s.get('underlyingType') == 'COIN'
            ):
                crypto_symbols.add(s.get('symbol'))
                
        # 2. Fetch 24h volume
        ticker_url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
        response = requests.get(ticker_url, timeout=10)
        response.raise_for_status()
        tickers = response.json()
        
        # Filter for crypto symbols only
        crypto_tickers = [t for t in tickers if t['symbol'] in crypto_symbols]
        # Sort by quoteVolume (volume in USDT)
        crypto_tickers.sort(key=lambda x: float(x.get('quoteVolume', 0)), reverse=True)
        
        # Get top 15 trending (highest volume)
        top_trending = [t['symbol'] for t in crypto_tickers[:15]]
        
        for symbol in top_trending:
            watchlist.add(symbol)
            
    except Exception as e:
        print(f"Error fetching trending coins: {e}")
        return fallback_watchlist
        
    return [(f"{sym}.P", "BINANCE") for sym in sorted(list(watchlist))]

TOKEN_WATCHLIST = get_dynamic_watchlist()

# ========================================
# Intervals phân tích
# ========================================
ANALYSIS_INTERVALS = {
    "1m": Interval.INTERVAL_1_MINUTE,
    "15m": Interval.INTERVAL_15_MINUTES,
    "1h": Interval.INTERVAL_1_HOUR,
    "4h": Interval.INTERVAL_4_HOURS,
}

PRIMARY_INTERVAL = "15m"

# ========================================
# Ngưỡng phân tích kỹ thuật
# ========================================
THRESHOLDS = {
    "rsi_oversold": 30,
    "rsi_overbought": 70,
    "rsi_extreme_oversold": 20,
    "rsi_extreme_overbought": 80,
    "adx_strong_trend": 25,
    "adx_very_strong_trend": 50,
    "min_signal_strength": 0.6,
    "volume_spike_multiplier": 1.5,
}

# ========================================
# Gemini AI Settings
# ========================================
GEMINI_MODEL = "gemini-2.0-flash"
GEMINI_SYSTEM_PROMPT = """Bạn là một chuyên gia phân tích kỹ thuật (Technical Analyst) cho thị trường cryptocurrency.
Nhiệm vụ của bạn là phân tích dữ liệu chỉ báo kỹ thuật và đưa ra nhận định khách quan.

NGUYÊN TẮC:
1. Phân tích dựa HOÀN TOÀN trên dữ liệu indicators được cung cấp
2. Đưa ra nhận định rõ ràng, không mập mờ
3. Luôn đề cập đến rủi ro và mức cắt lỗ
4. Xác định các mức hỗ trợ/kháng cự dựa trên Moving Averages và Bollinger Bands
5. KHÔNG BAO GIỜ đảm bảo lợi nhuận - đây là phân tích kỹ thuật, không phải lời khuyên tài chính

PHƯƠNG PHÁP PHÂN TÍCH:
- Xem xét RSI để đánh giá quá mua/quá bán
- Phân tích MACD crossover và histogram để xác định momentum
- So sánh giá với các đường EMA/SMA để xác định xu hướng
- Kiểm tra Bollinger Bands để đánh giá volatility
- Đánh giá ADX để xác định sức mạnh xu hướng
- Kết hợp Stochastic và CCI để xác nhận tín hiệu

ĐỊNH DẠNG OUTPUT (JSON):
{
    "summary": "Nhận định tổng quan ngắn gọn bằng tiếng Việt (2-4 câu)",
    "action": "STRONG_BUY | BUY | HOLD | SELL | STRONG_SELL",
    "confidence": <số từ 0 đến 100>,
    "risk_level": "LOW | MEDIUM | HIGH | VERY_HIGH",
    "target_price": "Mức giá mục tiêu (nếu có đủ dữ liệu)",
    "stop_loss": "Mức cắt lỗ khuyến nghị",
    "support_levels": "Các mức hỗ trợ quan trọng",
    "resistance_levels": "Các mức kháng cự quan trọng",
    "key_factors": "3-5 yếu tố chính dẫn đến nhận định này"
}

CHỈ trả về JSON, KHÔNG thêm text hay markdown nào khác."""

# ========================================
# Telegram Message Settings
# ========================================
MAX_MESSAGE_LENGTH = 4096
SEND_DELAY_SECONDS = 1.5

RECOMMENDATION_EMOJI = {
    "STRONG_BUY": "🟢🟢",
    "BUY": "🟢",
    "NEUTRAL": "⚪",
    "SELL": "🔴",
    "STRONG_SELL": "🔴🔴",
}

RISK_EMOJI = {
    "LOW": "🟢 THẤP",
    "MEDIUM": "🟡 TRUNG BÌNH",
    "HIGH": "🟠 CAO",
    "VERY_HIGH": "🔴 RẤT CAO",
}

ACTION_EMOJI = {
    "STRONG_BUY": "🚀 MUA MẠNH",
    "BUY": "📈 MUA",
    "HOLD": "⏸️ GIỮ",
    "SELL": "📉 BÁN",
    "STRONG_SELL": "🔻 BÁN MẠNH",
}
```

---

## 2. models.py (Định Nghĩa Data Model)
```python
"""
Data models for Crypto AI Agent.
Sử dụng dataclasses để truyền dữ liệu giữa các module.
"""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class TokenAnalysis:
    """Kết quả phân tích kỹ thuật từ TradingView cho một token."""

    symbol: str                    # VD: "BTCUSDT"
    exchange: str                  # VD: "BINANCE"
    interval: str                  # VD: "4h"
    timestamp: datetime = field(default_factory=datetime.now)

    # Recommendation summary
    recommendation: str = "NEUTRAL"  # STRONG_BUY, BUY, NEUTRAL, SELL, STRONG_SELL
    buy_count: int = 0
    sell_count: int = 0
    neutral_count: int = 0

    # Key indicators
    rsi: Optional[float] = None
    macd: Optional[float] = None
    macd_signal: Optional[float] = None    # Bollinger Bands
    bb_upper: Optional[float] = None
    bb_lower: Optional[float] = None
    bb_mid: Optional[float] = None
    
    # Pin Bar / Price Action
    is_bullish_pinbar: Optional[bool] = None
    is_bearish_pinbar: Optional[bool] = None
    
    # Recommendations
    confidence: int = 0
    risk_level: str = "MEDIUM"
    
    # Paper Trading properties
    margin: float = 0.0
    
    # Trade Setup
    entry_price: Optional[float] = None
    tp_price: Optional[float] = None
    sl_price: Optional[float] = None
    tp_pct: Optional[float] = None
    sl_pct: Optional[float] = None
    
    ema_10: Optional[float] = None
    ema_20: Optional[float] = None
    ma_9: Optional[float] = None
    ma_25: Optional[float] = None
    ob_support: Optional[float] = None
    ob_resistance: Optional[float] = None
    bb_middle: Optional[float] = None
    adx: Optional[float] = None
    stoch_k: Optional[float] = None
    stoch_d: Optional[float] = None
    cci: Optional[float] = None
    williams_r: Optional[float] = None
    atr: Optional[float] = None
    volume: Optional[float] = None
    volume_ma: Optional[float] = None
    close_price: Optional[float] = None

    # Raw indicators dict (for AI analysis)
    raw_indicators: dict = field(default_factory=dict)
    raw_oscillators: dict = field(default_factory=dict)
    raw_moving_averages: dict = field(default_factory=dict)

    @property
    def is_strong_signal(self) -> bool:
        """Kiểm tra xem tín hiệu có mạnh không."""
        return self.recommendation in ("STRONG_BUY", "STRONG_SELL")

    @property
    def is_actionable(self) -> bool:
        """Kiểm tra xem tín hiệu có đáng chú ý (không NEUTRAL)."""
        return self.recommendation != "NEUTRAL"

    @property
    def signal_strength(self) -> float:
        """Tính độ mạnh tín hiệu từ 0 đến 1."""
        total = self.buy_count + self.sell_count + self.neutral_count
        if total == 0:
            return 0.0
        dominant = max(self.buy_count, self.sell_count)
        return dominant / total

    def to_indicator_summary(self) -> str:
        """Tạo summary text cho indicators (dùng để gửi cho AI)."""
        lines = [
            f"Symbol: {self.symbol} ({self.exchange})",
            f"Interval: {self.interval}",
            f"Close Price: {self.close_price}",
            f"Recommendation: {self.recommendation} (Buy: {self.buy_count}, Sell: {self.sell_count}, Neutral: {self.neutral_count})",
            "",
            "=== Bollinger Bands ===",
            f"Upper: {self.bb_upper} | Middle: {self.bb_mid} | Lower: {self.bb_lower}",
            "",
            "=== Pin Bar (Price Action) ===",
            f"Bullish Pin Bar (Rút chân lên): {self.is_bullish_pinbar}",
            f"Bearish Pin Bar (Rút chân xuống): {self.is_bearish_pinbar}",
        ]
        return "\n".join(lines)


@dataclass
class AIInsight:
    """Nhận định từ AI về một token."""

    symbol: str
    summary: str = ""               # Nhận định tổng quan
    action: str = "HOLD"            # BUY, SELL, HOLD, STRONG_BUY, STRONG_SELL
    confidence: int = 50            # Độ tin cậy (0-100%)
    risk_level: str = "MEDIUM"      # LOW, MEDIUM, HIGH, VERY_HIGH
    target_price: Optional[str] = None    # Mức giá mục tiêu (nếu có đủ dữ liệu)
    stop_loss: Optional[str] = None       # Mức cắt lỗ khuyến nghị
    support_levels: str = ""        # Các mức hỗ trợ
    resistance_levels: str = ""     # Các mức kháng cự
    key_factors: str = ""           # Các yếu tố chính


@dataclass
class MarketOverview:
    """Tổng quan thị trường."""

    timestamp: datetime = field(default_factory=datetime.now)
    total_tokens_scanned: int = 0
    strong_buy_count: int = 0
    buy_count: int = 0
    neutral_count: int = 0
    sell_count: int = 0
    strong_sell_count: int = 0
    market_sentiment: str = "NEUTRAL"  # BULLISH, SLIGHTLY_BULLISH, NEUTRAL, SLIGHTLY_BEARISH, BEARISH
    summary: str = ""
```

---

## 3. utils.py (Tiện Ích & Múi Giờ VN)
```python
"""
Utilities cho Crypto AI Agent.
Logging, formatting, rate limiting.
"""

import logging
import os
import sys
import asyncio
from datetime import datetime, timezone, timedelta
from functools import wraps


# ========================================
# Timezone: UTC+7 (Việt Nam)
# ========================================
VN_TIMEZONE = timezone(timedelta(hours=7))


def get_vn_time() -> datetime:
    """Lấy thời gian hiện tại theo múi giờ Việt Nam."""
    return datetime.now(VN_TIMEZONE)


def format_vn_time(dt: datetime = None) -> str:
    """Format thời gian theo kiểu Việt Nam."""
    if dt is None:
        dt = get_vn_time()
    else:
        # Nếu dt là naive (UTC), gán UTC và chuyển sang VN_TIMEZONE (+7)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        dt = dt.astimezone(VN_TIMEZONE)
    return dt.strftime("%d/%m/%Y %H:%M:%S")


# ========================================
# Logging Setup
# ========================================
def setup_logging(log_level: str = "INFO") -> logging.Logger:
    """
    Thiết lập logging cho toàn bộ agent.
    Output ra cả console và file.
    """
    logger = logging.getLogger("CryptoAgent")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))

    # Xóa handlers cũ (nếu có)
    logger.handlers.clear()

    # Format
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler (utf-8 để hỗ trợ emoji trên Windows)
    import io
    utf8_stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    console_handler = logging.StreamHandler(utf8_stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"agent_{get_vn_time().strftime('%Y%m%d')}.log")

    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


# Global logger instance
logger = setup_logging()


# ========================================
# Number Formatting
# ========================================
def format_price(price: float | None) -> str:
    """Format giá token cho dễ đọc."""
    if price is None:
        return "N/A"
    if price >= 1000:
        return f"${price:,.2f}"
    elif price >= 1:
        return f"${price:.4f}"
    elif price >= 0.01:
        return f"${price:.6f}"
    else:
        return f"${price:.8f}"


def format_number(value: float | None, decimals: int = 2) -> str:
    """Format số cho dễ đọc."""
    if value is None:
        return "N/A"
    return f"{value:.{decimals}f}"


def format_percentage(value: float | None) -> str:
    """Format phần trăm."""
    if value is None:
        return "N/A"
    return f"{value:.1f}%"


def format_large_number(value: float | None) -> str:
    """Format số lớn (volume, market cap)."""
    if value is None:
        return "N/A"
    if value >= 1_000_000_000:
        return f"{value / 1_000_000_000:.2f}B"
    elif value >= 1_000_000:
        return f"{value / 1_000_000:.2f}M"
    elif value >= 1_000:
        return f"{value / 1_000:.2f}K"
    return f"{value:.2f}"


# ========================================
# RSI Status
# ========================================
def get_rsi_status(rsi: float | None) -> str:
    """Lấy trạng thái RSI với emoji."""
    if rsi is None:
        return "N/A"
    if rsi <= 20:
        return f"{rsi:.1f} (Cực kỳ Quá bán ⚡⚡)"
    elif rsi <= 30:
        return f"{rsi:.1f} (Quá bán ⚡)"
    elif rsi >= 80:
        return f"{rsi:.1f} (Cực kỳ Quá mua 🔥🔥)"
    elif rsi >= 70:
        return f"{rsi:.1f} (Quá mua 🔥)"
    else:
        return f"{rsi:.1f} (Trung tính)"


# ========================================
# MACD Status
# ========================================
def get_macd_status(macd: float | None, signal: float | None, histogram: float | None) -> str:
    """Lấy trạng thái MACD."""
    if macd is None or signal is None:
        return "N/A"

    if histogram is not None:
        if histogram > 0 and macd > signal:
            return "Bullish ✅ (Histogram dương)"
        elif histogram < 0 and macd < signal:
            return "Bearish ❌ (Histogram âm)"

    if macd > signal:
        return "Bullish Crossover ✅"
    elif macd < signal:
        return "Bearish Crossover ❌"
    return "Neutral ➖"


# ========================================
# Rate Limiter (cho Telegram API)
# ========================================
class RateLimiter:
    """Simple rate limiter để tránh Telegram API rate limit."""

    def __init__(self, min_interval: float = 1.5):
        self.min_interval = min_interval
        self._last_call = 0.0

    async def wait(self):
        """Đợi nếu cần trước khi gọi API tiếp."""
        import time
        now = time.time()
        elapsed = now - self._last_call
        if elapsed < self.min_interval:
            await asyncio.sleep(self.min_interval - elapsed)
        self._last_call = time.time()


# ========================================
# Escape Markdown V2 (cho Telegram)
# ========================================
def escape_markdown_v2(text: str) -> str:
    """Escape các ký tự đặc biệt cho Telegram MarkdownV2."""
    special_chars = ['_', '*', '[', ']', '(', ')', '~', '`', '>', '#', '+', '-', '=', '|', '{', '}', '.', '!']
    for char in special_chars:
        text = text.replace(char, f'\\{char}')
    return text
```

---

## 4. telegram_bot.py (Tích Hợp Broadcast @ttestinbg)
```python
"""
Telegram Bot Module.
Gửi tín hiệu phân tích kỹ thuật và tổng quan thị trường qua Telegram.
"""

import asyncio
from telegram import Bot
from telegram.ext import ApplicationBuilder, Application
from telegram.constants import ParseMode
from models import TokenAnalysis, AIInsight, MarketOverview
from config import (
    TELEGRAM_BOT_TOKEN,
    TELEGRAM_CHAT_ID,
    RECOMMENDATION_EMOJI,
    RISK_EMOJI,
    ACTION_EMOJI,
    SEND_DELAY_SECONDS,
)
from utils import (
    logger,
    format_price,
    format_number,
    format_vn_time,
    get_rsi_status,
    get_macd_status,
    RateLimiter,
)


class TelegramNotifier:
    """Gửi thông báo phân tích crypto qua Telegram."""

    def __init__(self):
        if not TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN chưa được cấu hình! Kiểm tra file .env")
        if not TELEGRAM_CHAT_ID:
            raise ValueError("TELEGRAM_CHAT_ID chưa được cấu hình! Kiểm tra file .env")

        self.app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
        self.bot = self.app.bot
        self.chat_id = TELEGRAM_CHAT_ID
        self.rate_limiter = RateLimiter(min_interval=SEND_DELAY_SECONDS)
        logger.info("📨 Telegram Notifier đã khởi tạo")

    async def send_message(self, text: str, parse_mode: str = ParseMode.HTML, reply_to_message_id: int = None, chat_id: str = None):
        """
        Gửi tin nhắn tới Telegram chat.
        Hỗ trợ gửi tới cả danh sách chat mặc định (bao gồm group @ttestinbg).
        """
        await self.rate_limiter.wait()

        # Định nghĩa các chat nhận tin nhắn (nếu không truyền chat_id cụ thể)
        targets = [chat_id] if chat_id else [self.chat_id, "@ttestinbg"]
        last_msg = None

        for target in targets:
            try:
                if len(text) > 4096:
                    chunks = self._split_message(text)
                    for chunk in chunks:
                        last_msg = await self.bot.send_message(
                            chat_id=target,
                            text=chunk,
                            parse_mode=parse_mode,
                            reply_to_message_id=reply_to_message_id
                        )
                        await self.rate_limiter.wait()
                else:
                    last_msg = await self.bot.send_message(
                        chat_id=target,
                        text=text,
                        parse_mode=parse_mode,
                        reply_to_message_id=reply_to_message_id
                    )
                logger.info(f"✅ Đã gửi tin nhắn Telegram tới {target}")
            except Exception as e:
                logger.error(f"❌ Lỗi gửi Telegram tới {target}: {e}")
                # Thử gửi lại không có parse_mode nếu lỗi formatting
                try:
                    last_msg = await self.bot.send_message(
                        chat_id=target,
                        text=text[:4096],
                        reply_to_message_id=reply_to_message_id
                    )
                    logger.info(f"✅ Đã gửi tin nhắn Telegram không parse_mode tới {target}")
                except Exception as e2:
                    logger.error(f"❌ Lỗi gửi Telegram tới {target} (lần 2): {e2}")

        return last_msg

    async def send_signal(self, token_analysis: TokenAnalysis, ai_insight: AIInsight):
        """Gửi tín hiệu đầu tư cho một token."""
        is_long = token_analysis.is_bullish_pinbar
        is_short = token_analysis.is_bearish_pinbar
        
        # Chỉ gửi nếu thực sự có tín hiệu
        if not is_long and not is_short:
            return
            
        base_symbol = token_analysis.symbol.replace("USDT", "").replace(".P", "")
        
        if is_long:
            header = f"🟢 LONG {base_symbol}"
        else:
            header = f"🔴 SHORT {base_symbol}"
        
        # Thông tin chiến lược
        trigger = token_analysis.raw_indicators.get("trigger_level", "BB Breakout")
        h4_trend = token_analysis.raw_indicators.get("h4_trend", "N/A")
        rsi_val = token_analysis.raw_indicators.get("rsi", "N/A")
        vol_ratio = token_analysis.raw_indicators.get("vol_ratio", 0)
        squeeze = token_analysis.raw_indicators.get("squeeze", False)
        
        h4_icon = "📈" if h4_trend == "UP" else "📉"
        squeeze_tag = "🔥 SQUEEZE!" if squeeze else ""
            
        entry_price = token_analysis.entry_price or 0.0
        tp_price = token_analysis.tp_price or 0.0
        sl_price = token_analysis.sl_price or 0.0
        tp_pct = token_analysis.tp_pct or 0.0
        sl_pct = token_analysis.sl_pct or 0.0
        
        msg_lines = [
            f"<b>{header}</b>",
            f"⚡ {trigger} {squeeze_tag}",
            f"{h4_icon} H4 Trend: <b>{h4_trend}</b> | RSI: {rsi_val} | Vol: {vol_ratio}x",
            "",
            f"🎯 Entry (Fib 0.5): {format_price(entry_price)}",
            f"✅ TP: {format_price(tp_price)} (+{tp_pct:.2f}%)",
            f"❌ SL: {format_price(sl_price)} (-{sl_pct:.2f}%)",
            "",
            f"🕐 {format_vn_time()} | {token_analysis.interval}"
        ]

        message = "\n".join(msg_lines)
        msg = await self.send_message(message)
        if msg:
            return msg.message_id
        return None

    async def send_market_overview(self, overview: MarketOverview):
        """Gửi tổng quan thị trường."""
        sentiment_map = {
            "BULLISH": "🟢🟢 TĂNG MẠNH",
            "SLIGHTLY_BULLISH": "🟢 TĂNG NHẸ",
            "NEUTRAL": "⚪ TRUNG TÍNH",
            "SLIGHTLY_BEARISH": "🔴 GIẢM NHẸ",
            "BEARISH": "🔴🔴 GIẢM MẠNH",
        }
        sentiment_text = sentiment_map.get(overview.market_sentiment, "⚪ TRUNG TÍNH")

        msg_lines = [
            "📋 <b>TỔNG QUAN THỊ TRƯỜNG CRYPTO</b>",
            "━━━━━━━━━━━━━━━━━━━━",
            f"🌡️ Tâm lý: <b>{sentiment_text}</b>",
            f"📊 Đã quét: {overview.total_tokens_scanned} token",
            "",
            "📈 <b>Phân bổ tín hiệu:</b>",
            f"├ 🟢🟢 Strong Buy: {overview.strong_buy_count}",
            f"├ 🟢 Buy: {overview.buy_count}",
            f"├ ⚪ Neutral: {overview.neutral_count}",
            f"├ 🔴 Sell: {overview.sell_count}",
            f"└ 🔴🔴 Strong Sell: {overview.strong_sell_count}",
        ]

        if overview.summary:
            msg_lines.extend([
                "",
                "🧠 <b>Nhận định AI:</b>",
                overview.summary,
            ])

        msg_lines.extend([
            "",
            "━━━━━━━━━━━━━━━━━━━━",
            f"🕐 {format_vn_time()}",
            "⚠️ <i>Đây không phải lời khuyên tài chính. DYOR!</i>",
        ])

        message = "\n".join(msg_lines)
        await self.send_message(message)

    async def send_startup_message(self):
        """Gửi tin nhắn khi agent khởi động."""
        from config import TOKEN_WATCHLIST
        
        msg = (
            "🤖 <b>CRYPTO AI AGENT ĐÃ KHỞI ĐỘNG!</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"⏱ Chu kỳ quét: Liên tục (Continuous)\n"
            f"📋 Watchlist: {len(TOKEN_WATCHLIST)} token\n"
            f"🕐 Thời gian: {format_vn_time()}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "✅ Agent đang hoạt động 24/7. Bạn sẽ nhận tín hiệu khi có cơ hội!"
        )
        await self.send_message(msg)

    def _split_message(self, text: str, max_length: int = 4096) -> list[str]:
        """Chia tin nhắn dài thành nhiều phần."""
        if len(text) <= max_length:
            return [text]

        chunks = []
        lines = text.split("\n")
        current_chunk = ""

        for line in lines:
            if len(current_chunk) + len(line) + 1 > max_length:
                chunks.append(current_chunk)
                current_chunk = line
            else:
                current_chunk += ("\n" if current_chunk else "") + line

        if current_chunk:
            chunks.append(current_chunk)

        return chunks
```

---

## 5. scanner_v2.py (Bộ Quét BB Squeeze & Tối Ưu SL > 2.0%)
```python
"""
Scanner V2 - BB Squeeze Breakout Strategy.
"""

import requests
import pandas as pd
import pandas_ta as ta_lib
from datetime import datetime
from models import TokenAnalysis
from config import TOKEN_WATCHLIST, PRIMARY_INTERVAL
from utils import logger


class ScannerV2:
    """Scanner chiến lược BB Squeeze Breakout + H4 MACD + Volume + RSI + Fib."""

    def __init__(self):
        self.base_url = "https://api.binance.com/api/v3/klines"
        self._h4_trend_cache = {}
        self._h4_cache_time = {}

    def fetch_binance_klines(self, symbol: str, interval: str, limit: int = 250) -> pd.DataFrame:
        """Lấy dữ liệu nến từ Binance API."""
        interval_map = {"1m": "1m", "15m": "15m", "1h": "1h", "4h": "4h", "1d": "1d"}
        binance_interval = interval_map.get(interval, "15m")

        if symbol.endswith(".P"):
            url = "https://fapi.binance.com/fapi/v1/klines"
            api_symbol = symbol[:-2]
        else:
            url = self.base_url
            api_symbol = symbol

        params = {"symbol": api_symbol, "interval": binance_interval, "limit": limit}

        try:
            response = requests.get(url, params=params, timeout=10)
            response.raise_for_status()
            data = response.json()

            df = pd.DataFrame(data, columns=[
                "timestamp", "open", "high", "low", "close", "volume",
                "close_time", "quote_asset_volume", "number_of_trades",
                "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
            ])

            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = pd.to_numeric(df[col], errors='coerce')

            df['datetime'] = pd.to_datetime(df['timestamp'], unit='ms')
            df.set_index('datetime', inplace=True)

            return df
        except Exception as e:
            logger.error(f"[V2] Error fetching klines for {symbol} ({interval}): {e}")
            return pd.DataFrame()

    def get_h4_trend(self, symbol: str) -> str:
        """Lấy xu hướng H4 bằng MACD(12,26,9)."""
        now = datetime.now()
        cache_key = symbol

        if cache_key in self._h4_cache_time:
            elapsed = (now - self._h4_cache_time[cache_key]).total_seconds()
            if elapsed < 900:  # 15 phút
                return self._h4_trend_cache.get(cache_key, "NEUTRAL")

        df_h4 = self.fetch_binance_klines(symbol, "4h", limit=50)
        if df_h4.empty or len(df_h4) < 30:
            return "NEUTRAL"

        try:
            macd_df = ta_lib.macd(df_h4['close'], fast=12, slow=26, signal=9)
            if macd_df is None or macd_df.empty:
                return "NEUTRAL"

            macd_col = [c for c in macd_df.columns if 'MACD_' in c and 'MACDs' not in c and 'MACDh' not in c][0]
            signal_col = [c for c in macd_df.columns if 'MACDs_' in c][0]

            macd_val = macd_df[macd_col].iloc[-1]
            signal_val = macd_df[signal_col].iloc[-1]

            if pd.isna(macd_val) or pd.isna(signal_val):
                trend = "NEUTRAL"
            elif macd_val > signal_val:
                trend = "UP"
            else:
                trend = "DOWN"

            self._h4_trend_cache[cache_key] = trend
            self._h4_cache_time[cache_key] = now
            return trend

        except Exception as e:
            logger.error(f"[V2] Error calculating H4 MACD for {symbol}: {e}")
            return "NEUTRAL"

    def is_bb_squeeze(self, df: pd.DataFrame, bbu_col: str, bbl_col: str, lookback: int = 20) -> bool:
        """Kiểm tra BB đang ở trạng thái Squeeze (co hẹp)."""
        if len(df) < lookback + 5:
            return False

        bbm_col = [c for c in df.columns if c.startswith('BBM')][0]
        df_temp = df.copy()
        df_temp['bb_width'] = (df_temp[bbu_col] - df_temp[bbl_col]) / df_temp[bbm_col]

        current_width = df_temp['bb_width'].iloc[-1]
        avg_width = df_temp['bb_width'].iloc[-(lookback + 5):-1].mean()

        if pd.isna(current_width) or pd.isna(avg_width) or avg_width == 0:
            return False

        return current_width < avg_width * 0.80

    def scan_token(self, symbol: str, exchange: str, interval_key: str = None) -> TokenAnalysis | None:
        """Quét tín hiệu BB Squeeze Breakout."""
        if interval_key is None:
            interval_key = PRIMARY_INTERVAL

        df = self.fetch_binance_klines(symbol, interval_key, limit=250)
        if df.empty or len(df) < 50:
            return None

        try:
            # Bollinger Bands (20, 2)
            df.ta.bbands(length=20, std=2, append=True)
            bbl_col = [c for c in df.columns if c.startswith('BBL')][0]
            bbm_col = [c for c in df.columns if c.startswith('BBM')][0]
            bbu_col = [c for c in df.columns if c.startswith('BBU')][0]

            # RSI (14)
            df['rsi'] = ta_lib.rsi(df['close'], length=14)

            # Volume MA (10 nến)
            df['vol_ma10'] = df['volume'].rolling(window=10).mean()

            last = df.iloc[-1]
            o, c, h, l = last['open'], last['close'], last['high'], last['low']
            vol, rsi_val, vol_ma = last['volume'], last['rsi'], last['vol_ma10']
            bb_upper, bb_lower, bb_middle = last[bbu_col], last[bbl_col], last[bbm_col]

            token_analysis = TokenAnalysis(symbol=symbol, exchange="BINANCE", interval=interval_key)
            token_analysis.close_price = c
            token_analysis.volume = vol
            token_analysis.rsi = rsi_val
            token_analysis.bb_lower, token_analysis.bb_middle, token_analysis.bb_upper = bb_lower, bb_middle, bb_upper

            if any(pd.isna(x) for x in [rsi_val, vol_ma, bb_upper, bb_lower]):
                token_analysis.recommendation = "NEUTRAL"
                return token_analysis

            is_breakout_up = c > bb_upper
            is_breakout_down = c < bb_lower
            volume_ok = vol >= (vol_ma * 1.5) if vol_ma > 0 else False
            squeeze = self.is_bb_squeeze(df, bbu_col, bbl_col)
            h4_trend = self.get_h4_trend(symbol)

            candle_range = h - l
            if candle_range == 0:
                token_analysis.recommendation = "NEUTRAL"
                return token_analysis

            # --- LONG SIGNAL ---
            if is_breakout_up and volume_ok and h4_trend == "UP" and rsi_val < 80:
                entry = h - (candle_range * 0.50)   # Entry: Fib 0.5
                sl = l           # SL dưới Low nến breakout
                fib_12_ext = l + (candle_range * 1.2)
                risk = entry - sl
                tp = max(fib_12_ext, entry + (risk * 2.0))

                if risk > 0:
                    sl_pct = (risk / entry) * 100
                    if sl_pct > 2.0:
                        token_analysis.recommendation = "STRONG_BUY"
                        token_analysis.is_bullish_pinbar = True
                        token_analysis.entry_price, token_analysis.sl_price, token_analysis.tp_price = entry, sl, tp
                        token_analysis.sl_pct = sl_pct
                        token_analysis.tp_pct = ((tp - entry) / entry) * 100
                        token_analysis.raw_indicators = {
                            "trigger_level": f"BB Breakout ↑{' (Squeeze)' if squeeze else ''}",
                            "h4_trend": h4_trend,
                            "rsi": round(rsi_val, 1),
                            "vol_ratio": round(vol / vol_ma, 1) if vol_ma > 0 else 0,
                            "squeeze": squeeze
                        }

            # --- SHORT SIGNAL ---
            elif is_breakout_down and volume_ok and h4_trend == "DOWN" and rsi_val > 20:
                entry = l + (candle_range * 0.50)    # Entry: Fib 0.5
                sl = h           # SL trên High nến breakout
                fib_12_ext = h - (candle_range * 1.2)
                risk = sl - entry
                tp = min(fib_12_ext, entry - (risk * 2.0))

                if risk > 0:
                    sl_pct = (risk / entry) * 100
                    if sl_pct > 2.0:
                        token_analysis.recommendation = "STRONG_SELL"
                        token_analysis.is_bearish_pinbar = True
                        token_analysis.entry_price, token_analysis.sl_price, token_analysis.tp_price = entry, sl, tp
                        token_analysis.sl_pct = sl_pct
                        token_analysis.tp_pct = ((entry - tp) / entry) * 100
                        token_analysis.raw_indicators = {
                            "trigger_level": f"BB Breakout ↓{' (Squeeze)' if squeeze else ''}",
                            "h4_trend": h4_trend,
                            "rsi": round(rsi_val, 1),
                            "vol_ratio": round(vol / vol_ma, 1) if vol_ma > 0 else 0,
                            "squeeze": squeeze
                        }

            # Finalize counts
            if token_analysis.recommendation == "STRONG_BUY":
                token_analysis.buy_count = 15
            elif token_analysis.recommendation == "STRONG_SELL":
                token_analysis.sell_count = 15
            else:
                token_analysis.neutral_count = 10

            return token_analysis

        except Exception as e:
            logger.error(f"[V2] ❌ Error scanning {symbol}: {e}")
            return None

    def scan_all_tokens(self, interval_key: str = None) -> list[TokenAnalysis]:
        results = []
        for symbol, exchange in TOKEN_WATCHLIST:
            analysis = self.scan_token(symbol, exchange, interval_key)
            if analysis is not None:
                results.append(analysis)
        return results

    def filter_signals(self, analyses: list[TokenAnalysis]) -> list[TokenAnalysis]:
        return [a for a in analyses if a.recommendation in ["STRONG_BUY", "STRONG_SELL"]]
```

---

## 6. main.py (Xử Lý Tương Tác Telegram & Luồng Quét)
```python
"""
Crypto AI Agent - Main Entry Point.
"""

import asyncio
import signal
import sys
import argparse
import re
import os
import pandas as pd
from datetime import datetime
from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, filters, ApplicationBuilder
from apscheduler.schedulers.asyncio import AsyncIOScheduler

from config import SCAN_INTERVAL_MINUTES, TELEGRAM_BOT_TOKEN
from scanner_v2 import ScannerV2
from telegram_bot import TelegramNotifier
from utils import logger, format_price, format_vn_time

# Global States
virtual_balance = 100.0
active_trades = {}
bot_status = "Đang quét thị trường..."
scanner = ScannerV2()
notifier = TelegramNotifier()

async def get_lowcap_potentials() -> str:
    """Quét toàn bộ các token Lowcap trên Binance Futures để tìm các cơ hội tăng trưởng tốt."""
    try:
        import requests
        import pandas_ta as ta
        
        info_url = "https://fapi.binance.com/fapi/v1/exchangeInfo"
        res = await asyncio.to_thread(requests.get, info_url, timeout=10)
        res.raise_for_status()
        exchange_info = res.json()
        
        crypto_symbols = set()
        stablecoins = ("USDC", "FDUSD", "BUSD", "DAI", "EUR", "TUSD", "AEUR")
        for s in exchange_info.get('symbols', []):
            symbol = s.get('symbol')
            if (
                s.get('quoteAsset') == 'USDT' and 
                s.get('status') == 'TRADING' and 
                s.get('contractType') == 'PERPETUAL' and 
                s.get('underlyingType') == 'COIN' and
                not symbol.startswith(stablecoins)
            ):
                crypto_symbols.add(symbol)
        
        ticker_url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
        res = await asyncio.to_thread(requests.get, ticker_url, timeout=10)
        res.raise_for_status()
        tickers = res.json()
        
        lowcap_tickers = []
        for t in tickers:
            symbol = t['symbol']
            if symbol in crypto_symbols:
                vol = float(t.get('quoteVolume', 0))
                if 3_000_000 <= vol <= 40_000_000:
                    lowcap_tickers.append({
                        'symbol': symbol,
                        'volume': vol,
                        'priceChangePercent': float(t.get('priceChangePercent', 0)),
                        'lastPrice': float(t.get('lastPrice', 0))
                    })
        
        if not lowcap_tickers:
            return "Không tìm thấy token lowcap nào."
            
        sem = asyncio.Semaphore(20)
        async def fetch_klines(symbol):
            url = "https://fapi.binance.com/fapi/v1/klines"
            async with sem:
                try:
                    resp = await asyncio.to_thread(requests.get, url, params={"symbol": symbol, "interval": "15m", "limit": 50}, timeout=10)
                    if resp.status_code == 200:
                        return symbol, resp.json()
                except Exception:
                    pass
            return symbol, None
            
        tasks = [fetch_klines(item['symbol']) for item in lowcap_tickers]
        results = await asyncio.gather(*tasks)
        
        potentials = []
        for symbol, klines in results:
            if not klines or len(klines) < 30:
                continue
                
            df = pd.DataFrame(klines, columns=[
                "timestamp", "open", "high", "low", "close", "volume",
                "close_time", "quote_asset_volume", "number_of_trades",
                "taker_buy_base_asset_volume", "taker_buy_quote_asset_volume", "ignore"
            ])
            for col in ["open", "high", "low", "close", "volume"]:
                df[col] = pd.to_numeric(df[col], errors='coerce')
                
            middle = df['close'].rolling(20).mean()
            std = df['close'].rolling(20).std()
            upper = middle + (2 * std)
            lower = middle - (2 * std)
            
            latest_close = df['close'].iloc[-1]
            latest_upper = upper.iloc[-1]
            latest_lower = lower.iloc[-1]
            latest_middle = middle.iloc[-1]
            
            bb_width = (latest_upper - latest_lower) / latest_middle if latest_middle > 0 else 0
            vol_ma = df['volume'].rolling(10).mean().iloc[-1]
            latest_vol = df['volume'].iloc[-1]
            vol_ratio = latest_vol / vol_ma if vol_ma > 0 else 0
            
            rsi_series = ta.rsi(df['close'], length=14)
            rsi = rsi_series.iloc[-1] if rsi_series is not None and not rsi_series.empty else 50
            
            score = 0
            reasons = []
            
            if bb_width < 0.025:
                score += 45
                reasons.append("Siêu nén BB (BBW &lt; 2.5%)")
            elif bb_width < 0.045:
                score += 25
                reasons.append("Nén BB (BBW &lt; 4.5%)")
                
            if vol_ratio > 2.5:
                score += 35
                reasons.append(f"Vol đột biến (x{vol_ratio:.1f})")
            elif vol_ratio > 1.6:
                score += 20
                reasons.append(f"Vol tăng mạnh (x{vol_ratio:.1f})")
                
            bb_range = latest_upper - latest_lower
            bb_position = (latest_close - latest_lower) / bb_range if bb_range > 0 else 0.5
            if bb_position > 0.75:
                score += 20
                reasons.append("Sát dải trên BB (Chuẩn bị Breakout)")
            elif bb_position < 0.25:
                score += 10
                reasons.append("Chạm hỗ trợ dưới BB")
                
            if 50 <= rsi <= 65:
                score += 15
                reasons.append("RSI duy trì đà tăng (50-65)")
            elif rsi < 30:
                score += 15
                reasons.append("RSI Quá bán (Lực mua hồi)")
                
            if score >= 35:
                ticker_info = next((item for item in lowcap_tickers if item['symbol'] == symbol), {})
                vol_24h = ticker_info.get('volume', 0)
                change_24h = ticker_info.get('priceChangePercent', 0)
                
                potentials.append({
                    'symbol': symbol,
                    'price': latest_close,
                    'bb_width': bb_width,
                    'vol_ratio': vol_ratio,
                    'rsi': rsi,
                    'score': score,
                    'reasons': reasons,
                    'volume_24h': vol_24h,
                    'change_24h': change_24h
                })
                
        potentials.sort(key=lambda x: x['score'], reverse=True)
        top_potentials = potentials[:10]
        if not top_potentials:
            return "Không tìm thấy token lowcap tiềm năng nào."
            
        msg_lines = [
            "💎 <b>TOP 10 LOWCAP TIỀM NĂNG TĂNG TRƯỞNG (VOL 24H $3M - $40M)</b>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        
        for idx, item in enumerate(top_potentials, 1):
            symbol = item['symbol'].replace("USDT", "")
            price = item['price']
            change_24h = item['change_24h']
            change_icon = "🟢" if change_24h >= 0 else "🔴"
            change_sign = "+" if change_24h >= 0 else ""
            vol_m = item['volume_24h'] / 1_000_000
            reasons_str = " | ".join(item['reasons'])
            
            msg_lines.append(
                f"<b>{idx}. {symbol}</b>\n"
                f"├ Giá: <code>{price:,.4f}</code> USDT\n"
                f"├ Biến động 24h: {change_icon} <b>{change_sign}{change_24h:.2f}%</b>\n"
                f"├ Vol 24h: <code>{vol_m:.2f}M</code> USDT | RSI: <code>{item['rsi']:.1f}</code>\n"
                f"├ Chỉ số: BBW <code>{item['bb_width']*100:.1f}%</code> | Vol Ratio: <code>{item['vol_ratio']:.1f}x</code>\n"
                f"└ Tín hiệu: <i>{reasons_str}</i>\n"
                f"────────────────────"
            )
            
        return "\n".join(msg_lines)
    except Exception as e:
        logger.error(f"Lỗi khi quét lowcap: {e}", exc_info=True)
        return "❌ Có lỗi xảy ra khi quét các token Lowcap tiềm năng."

async def handle_telegram_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Xử lý tin nhắn từ người dùng trên Telegram."""
    if not update.message or not update.message.text:
        return
        
    text = update.message.text.strip()
    
    # Xử lý lệnh: "Lowcap"
    if text.lower() == "lowcap":
        await update.message.reply_text("🔍 Đang quét toàn bộ danh sách Lowcap trên Binance Futures. Vui lòng đợi khoảng 15-20 giây...")
        report = await get_lowcap_potentials()
        await update.message.reply_html(report)
        return

    # Xử lý lệnh: "wl" hoặc "watchlist"
    if text.lower() in ("wl", "watchlist"):
        from config import TOKEN_WATCHLIST
        if not TOKEN_WATCHLIST:
            await update.message.reply_text("Watchlist hiện tại trống.")
            return
        
        symbols = [item[0].replace(".P", "") for item in TOKEN_WATCHLIST]
        msg_lines = [
            f"📋 <b>WATCHLIST HIỆN TẠI ({len(symbols)} TOKENS)</b>",
            "<i>(Tự động cập nhật Top 15 volume + Top 15 Market Cap)</i>",
            "━━━━━━━━━━━━━━━━━━━━"
        ]
        for idx, sym in enumerate(symbols, 1):
            msg_lines.append(f"{idx:02d}. <code>{sym}</code>")
        await update.message.reply_html("\n".join(msg_lines))
        return

    # Xử lý lệnh: "reset"
    if text.lower() == "reset":
        global virtual_balance
        virtual_balance = 100.0
        await update.message.reply_text("🔄 Đã reset số dư tài khoản ảo (Virtual Balance) về $100.00!")
        return

    # Xử lý lệnh: "X lệnh gần đây"
    match = re.match(r'^(\d+)\s+lệnh gần đây$', text, re.IGNORECASE)
    if match:
        num_trades = int(match.group(1))
        csv_file = "backtest_portfolio_trades.csv"
        if not os.path.exists(csv_file):
            await update.message.reply_text("Không tìm thấy lịch sử giao dịch. Hãy chạy backtest trước.")
            return
            
        try:
            df = pd.read_csv(csv_file)
            if df.empty:
                await update.message.reply_text("Lịch sử giao dịch trống.")
                return
                
            filtered_df = df[df['sl_pct'] > 2.0]
            if filtered_df.empty:
                await update.message.reply_text("Không tìm thấy lệnh nào thỏa mãn SL > 2.0%.")
                return
                
            num_trades = min(num_trades, len(filtered_df))
            last_trades = filtered_df.iloc[-num_trades:]
            
            sim_balance = 100.0
            risk_pct = 0.02
            leverage = 50
            
            trade_reports = []
            blown = False
            blown_at = None
            
            for idx, (_, trade) in enumerate(last_trades.iterrows(), 1):
                symbol = trade['symbol'].replace("USDT", "").replace(".P", "")
                direction = "🟢 LONG" if trade['direction'] == 'LONG' else "🔴 SHORT"
                fill_time_dt = pd.to_datetime(trade['fill_time'])
                fill_time_str = format_vn_time(fill_time_dt)
                entry_price = float(trade['entry_price'])
                sl_price = float(trade['sl_price'])
                tp_price = float(trade['tp_price'])
                sl_pct = float(trade['sl_pct'])
                tp_pct = float(trade['tp_pct'])
                result = trade['result']
                
                if blown:
                    trade_reports.append(
                        f"⚪ <b>{direction} {symbol}</b>\n"
                        f"├ Khớp: {fill_time_str} (Giờ VN)\n"
                        f"└ Trạng thái: <b>Không vào lệnh</b> (Tài khoản đã cháy)\n"
                        f"────────────────────"
                    )
                    continue
                
                max_loss = sim_balance * risk_pct
                sl_pct_ratio = (sl_pct / 100) * leverage
                margin = max_loss / sl_pct_ratio if sl_pct_ratio > 0 else 0
                if margin > sim_balance:
                    margin = sim_balance
                    
                if result == 'WIN':
                    trade_pnl = margin * (tp_pct / 100) * leverage
                    sim_balance += trade_pnl
                    result_icon = "✅"
                else:
                    trade_pnl = margin * (sl_pct / 100) * leverage
                    sim_balance -= trade_pnl
                    trade_pnl = -trade_pnl
                    result_icon = "❌"
                    
                if sim_balance <= 0.01:
                    sim_balance = 0.0
                    blown = True
                    blown_at = idx
                
                pnl_str = f"{trade_pnl:+.2f} USDT" if not blown or sim_balance > 0 else "Cháy"
                bal_str = f"${sim_balance:,.2f}" if sim_balance > 0 else "$0.00"
                
                trade_reports.append(
                    f"{result_icon} <b>{direction} {symbol}</b>\n"
                    f"├ Khớp: {fill_time_str} (Giờ VN)\n"
                    f"├ Entry: {entry_price:.4f} | SL: {sl_price:.4f} | TP: {tp_price:.4f}\n"
                    f"└ Kết quả: <b>{result}</b> | PnL: <b>{pnl_str}</b> | Vốn: <b>{bal_str}</b>\n"
                    f"────────────────────"
                )
                
            chunk_size = 10
            for i in range(0, len(trade_reports), chunk_size):
                chunk = trade_reports[i:i+chunk_size]
                chunk_msg_lines = []
                
                if i == 0:
                    chunk_msg_lines.append(f"📋 <b>{num_trades} LỆNH GẦN ĐÂY NHẤT (GIẢ LẬP VỐN ĐẦU $100)</b>")
                    chunk_msg_lines.append("━━━━━━━━━━━━━━━━━━━━")
                
                chunk_msg_lines.extend(chunk)
                
                if i + chunk_size >= len(trade_reports):
                    if blown:
                        chunk_msg_lines.append(f"💀 <b>Tài khoản đã cháy về $0.00 tại lệnh thứ {blown_at}!</b>")
                    else:
                        chunk_msg_lines.append(f"💰 <b>Vốn cuối cùng sau {num_trades} lệnh: ${sim_balance:,.2f}</b>")
                
                await update.message.reply_html("\n".join(chunk_msg_lines))
                await asyncio.sleep(0.5)
                
            return
        except Exception as e:
            logger.error(f"Lỗi khi đọc lịch sử giao dịch: {e}", exc_info=True)
            await update.message.reply_text("Có lỗi xảy ra khi truy vấn lịch sử giao dịch.")
            return

    # Xử lý lệnh: "Trending"
    if text.lower() == "trending":
        await update.message.reply_text("🔍 Đang tải danh sách token trending từ Binance Futures...")
        try:
            import requests
            info_url = "https://fapi.binance.com/fapi/v1/exchangeInfo"
            res = requests.get(info_url, timeout=10)
            res.raise_for_status()
            exchange_info = res.json()
            
            crypto_symbols = set()
            for s in exchange_info.get('symbols', []):
                if (
                    s.get('quoteAsset') == 'USDT' and 
                    s.get('status') == 'TRADING' and 
                    s.get('contractType') == 'PERPETUAL' and 
                    s.get('underlyingType') == 'COIN'
                ):
                    crypto_symbols.add(s.get('symbol'))
            
            ticker_url = "https://fapi.binance.com/fapi/v1/ticker/24hr"
            res = requests.get(ticker_url, timeout=10)
            res.raise_for_status()
            tickers = res.json()
            
            crypto_tickers = [t for t in tickers if t['symbol'] in crypto_symbols]
            crypto_tickers.sort(key=lambda x: float(x.get('quoteVolume', 0)), reverse=True)
            
            top_15 = crypto_tickers[:15]
            
            msg_lines = [
                "🔥 <b>TOP 15 TOKEN TRENDING (VOLUME 24H CAO NHẤT)</b>",
                "━━━━━━━━━━━━━━━━━━━━"
            ]
            
            for idx, t in enumerate(top_15, 1):
                symbol = t['symbol'].replace("USDT", "")
                last_price = float(t['lastPrice'])
                price_change = float(t['priceChangePercent'])
                volume_usdt = float(t['quoteVolume'])
                vol_m = volume_usdt / 1_000_000
                change_icon = "🟢" if price_change >= 0 else "🔴"
                change_sign = "+" if price_change >= 0 else ""
                
                msg_lines.append(
                    f"<b>{idx}. {symbol}</b>\n"
                    f"├ Giá: <code>{last_price:,.4f}</code> USDT\n"
                    f"├ Biến động 24h: {change_icon} <b>{change_sign}{price_change:.2f}%</b>\n"
                    f"└ Vol 24h: <code>{vol_m:.2f}M</code> USDT\n"
                    f"────────────────────"
                )
                
            await update.message.reply_html("\n".join(msg_lines))
            return
        except Exception as e:
            logger.error(f"Lỗi: {e}")
            await update.message.reply_text("Lỗi tải danh sách.")
            return

    # Lọc các điều kiện khác...
    # (Xem chi tiết đầy đủ trong main.py gốc)
```
