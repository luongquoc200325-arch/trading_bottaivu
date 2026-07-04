"""
Utilities cho Crypto Trading Bot: logging, formatting, rate limiting.
"""

import logging
import os
import sys
import asyncio
from datetime import datetime, timezone, timedelta


# ========================================
# Timezone: UTC+7 (Viet Nam)
# ========================================
VN_TIMEZONE = timezone(timedelta(hours=7))


def get_vn_time() -> datetime:
    return datetime.now(VN_TIMEZONE)


def format_vn_time(dt: datetime = None) -> str:
    if dt is None:
        dt = get_vn_time()
    return dt.strftime("%H:%M:%S %d/%m/%Y")


# ========================================
# Logging
# ========================================
def setup_logging(log_level: str = "INFO") -> logging.Logger:
    logger = logging.getLogger("CryptoBot")
    logger.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    # Console (utf-8 de ho tro emoji tren Windows)
    import io
    utf8_stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    console_handler = logging.StreamHandler(utf8_stdout)
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File
    log_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "logs")
    os.makedirs(log_dir, exist_ok=True)
    log_file = os.path.join(log_dir, f"bot_{get_vn_time().strftime('%Y%m%d')}.log")
    file_handler = logging.FileHandler(log_file, encoding="utf-8")
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)

    return logger


logger = setup_logging()


# ========================================
# Number formatting
# ========================================
def format_price(price: float | None) -> str:
    if price is None:
        return "N/A"
    if price >= 1000:
        return f"${price:,.2f}"
    elif price >= 1:
        return f"${price:.4f}"
    elif price >= 0.01:
        return f"${price:.6f}"
    return f"${price:.8f}"


def format_number(value: float | None, decimals: int = 2) -> str:
    if value is None:
        return "N/A"
    return f"{value:.{decimals}f}"


# ========================================
# Rate limiter (Telegram API)
# ========================================
class RateLimiter:
    def __init__(self, min_interval: float = 1.5):
        self.min_interval = min_interval
        self._last_call = 0.0

    async def wait(self):
        import time
        now = time.time()
        elapsed = now - self._last_call
        if elapsed < self.min_interval:
            await asyncio.sleep(self.min_interval - elapsed)
        self._last_call = time.time()


def clean_symbol(symbol: str) -> str:
    """ETHUSDT.P -> ETH (bo ca .P futures va duoi USDT)."""
    return symbol.replace(".P", "").replace("USDT", "")
