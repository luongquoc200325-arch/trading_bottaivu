"""
Telegram Bot Module.
Gui tin hieu giao dich qua Telegram. Da bo phu thuoc AIInsight.
"""

from telegram.ext import ApplicationBuilder
from telegram.constants import ParseMode

from models import TokenAnalysis
from config import TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID, SEND_DELAY_SECONDS, LEVERAGE
from utils import logger, format_price, format_vn_time, clean_symbol, RateLimiter


class TelegramNotifier:
    def __init__(self):
        if not TELEGRAM_BOT_TOKEN:
            raise ValueError("TELEGRAM_BOT_TOKEN chua duoc cau hinh! Kiem tra .env")
        if not TELEGRAM_CHAT_ID:
            raise ValueError("TELEGRAM_CHAT_ID chua duoc cau hinh! Kiem tra .env")

        self.app = ApplicationBuilder().token(TELEGRAM_BOT_TOKEN).build()
        self.bot = self.app.bot
        self.chat_id = TELEGRAM_CHAT_ID
        self.rate_limiter = RateLimiter(min_interval=SEND_DELAY_SECONDS)
        logger.info("Telegram Notifier da khoi tao")

    async def send_message(self, text: str, parse_mode: str = ParseMode.HTML,
                           reply_to_message_id: int = None):
        await self.rate_limiter.wait()
        try:
            chunks = self._split_message(text) if len(text) > 4096 else [text]
            last_msg = None
            for chunk in chunks:
                last_msg = await self.bot.send_message(
                    chat_id=self.chat_id, text=chunk, parse_mode=parse_mode,
                    reply_to_message_id=reply_to_message_id,
                )
                if len(chunks) > 1:
                    await self.rate_limiter.wait()
            return last_msg
        except Exception as e:
            logger.error(f"Loi gui Telegram: {e}")
            try:  # thu lai khong parse_mode (loi formatting)
                return await self.bot.send_message(
                    chat_id=self.chat_id, text=text[:4096],
                    reply_to_message_id=reply_to_message_id,
                )
            except Exception as e2:
                logger.error(f"Loi gui Telegram (lan 2): {e2}")
                return None

    async def send_signal(self, ta: TokenAnalysis) -> int | None:
        if not ta.has_signal:
            return None
        base = clean_symbol(ta.symbol)
        header = f"🟢 LONG {base}" if ta.is_long else f"🔴 SHORT {base}"
        msg = "\n".join([
            f"<b>{header}</b>",
            f"Entry: {format_price(ta.entry_price)}",
            f"TP: {format_price(ta.tp_price)} ({(ta.tp_pct or 0):.2f}%)",
            f"SL: {format_price(ta.sl_price)} ({(ta.sl_pct or 0):.2f}%)",
            f"Margin: ${ta.margin:.2f} | Lev: x{int(LEVERAGE)}",
            f"RSI: {ta.rsi:.1f} | ADX: {ta.adx:.1f} | Trend: {ta.trend_bias}" if ta.rsi and ta.adx else "",
            "",
            f"🕐 {format_vn_time()} | {ta.interval}",
        ])
        m = await self.send_message(msg)
        return m.message_id if m else None

    async def send_startup_message(self):
        from config import TOKEN_WATCHLIST, LEVERAGE, INITIAL_BALANCE
        msg = (
            "🤖 <b>CRYPTO TRADING BOT DA KHOI DONG</b>\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            f"📋 Watchlist: {len(TOKEN_WATCHLIST)} token\n"
            f"⚙️ Leverage: x{int(LEVERAGE)} | Balance ao: ${INITIAL_BALANCE:.0f}\n"
            f"🕐 {format_vn_time()}\n"
            "━━━━━━━━━━━━━━━━━━━━\n"
            "✅ Dang hoat dong. Lenh: /balance /price /positions /status\n"
            "⚠️ <i>Day khong phai loi khuyen tai chinh. DYOR!</i>"
        )
        await self.send_message(msg)

    async def send_error_notification(self, error_msg: str):
        await self.send_message(
            "🚨 <b>CANH BAO LOI</b>\n━━━━━━━━━━━━━━━━━━━━\n"
            f"{error_msg}\n🕐 {format_vn_time()}"
        )

    def _split_message(self, text: str, max_length: int = 4096) -> list[str]:
        if len(text) <= max_length:
            return [text]
        chunks, current = [], ""
        for line in text.split("\n"):
            if len(current) + len(line) + 1 > max_length:
                chunks.append(current)
                current = line
            else:
                current += ("\n" if current else "") + line
        if current:
            chunks.append(current)
        return chunks
