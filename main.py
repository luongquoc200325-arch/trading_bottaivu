"""
Crypto Trading Bot - Main Entry Point.

Bot quet ETH (mac dinh) tren khung 1m, tim Pin Bar reversal tai Bollinger Band
co loc da khung + RSI/ADX/Volume, gui tin hieu va mo phong paper trading qua Telegram.
DA BO hoan toan phan AI/Gemini.

Usage:
    python main.py            # Chay lien tuc (paper trading + Telegram polling)
    python main.py --once     # Quet 1 lan roi thoat
    python main.py --test     # Gui tin nhan test qua Telegram
    python main.py --backtest # Backtest chien luoc tren du lieu lich su
"""

import asyncio
import argparse
import sys
from datetime import datetime

from telegram import Update
from telegram.ext import ContextTypes, MessageHandler, CommandHandler, filters

from config import (
    SCAN_INTERVAL_SECONDS, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
    PRIMARY_INTERVAL, TOKEN_WATCHLIST,
)
from scanner import BinanceScanner
from telegram_bot import TelegramNotifier
from trading import PaperTradingEngine
from utils import logger, format_vn_time, format_price, clean_symbol

# Global instances
scanner: BinanceScanner = None
notifier: TelegramNotifier = None
engine: PaperTradingEngine = None


def validate_config() -> bool:
    errors = []
    if not TELEGRAM_BOT_TOKEN or TELEGRAM_BOT_TOKEN == "your_telegram_bot_token_here":
        errors.append("TELEGRAM_BOT_TOKEN chua duoc cau hinh")
    if not TELEGRAM_CHAT_ID or TELEGRAM_CHAT_ID == "your_chat_id_here":
        errors.append("TELEGRAM_CHAT_ID chua duoc cau hinh")
    if errors:
        logger.error("Cau hinh khong hop le:")
        for e in errors:
            logger.error(f"  - {e}")
        logger.error("Huong dan: copy .env.example -> .env va dien gia tri.")
        return False
    return True


def initialize():
    global scanner, notifier, engine
    logger.info("Dang khoi tao Crypto Trading Bot...")
    scanner = BinanceScanner()
    notifier = TelegramNotifier()
    engine = PaperTradingEngine()
    logger.info("Tat ca module da san sang!")


def _is_authorized(update: Update) -> bool:
    """Chi xu ly tin nhan tu dung chat_id da cau hinh."""
    chat = update.effective_chat
    return chat is not None and str(chat.id) == str(TELEGRAM_CHAT_ID)


async def run_analysis_cycle():
    """1 chu ky: kiem tra TP/SL lenh dang mo -> neu rong thi tim tin hieu moi."""
    cycle_start = datetime.now()
    try:
        all_analyses = scanner.scan_all_tokens()
        if not all_analyses:
            return

        # 1) Kiem tra TP/SL cac lenh dang mo
        for msg_id, pos in list(engine.positions.items()):
            cur = next((a for a in all_analyses if a.symbol == pos.symbol), None)
            if not cur or not cur.close_price:
                continue
            closed, result, pnl = engine.check_close(pos, cur.close_price)
            if closed:
                sign = "+" if pnl >= 0 else "-"
                text = (f"{result}!\nPnL: {sign}${abs(pnl):.2f}\n"
                        f"Balance: ${engine.balance:.2f}")
                logger.info(f"Dong lenh {pos.symbol}: {result} {sign}${abs(pnl):.2f}")
                await notifier.send_message(text, reply_to_message_id=msg_id)

        # 2) Neu con lenh mo -> khong tim lenh moi
        if engine.positions:
            return

        ok, reason = engine.can_open_new_trade()
        if not ok:
            return

        # 3) Tim & gui tin hieu moi
        for ta in scanner.filter_signals(all_analyses):
            if engine.in_cooldown(ta.symbol):
                continue
            ta.margin = engine.compute_margin(ta.sl_pct or 0)
            if ta.margin <= 0:
                continue
            logger.info(f"Gui tin hieu {ta.symbol} {ta.recommendation}")
            msg_id = await notifier.send_signal(ta)
            if msg_id:
                engine.open_position(ta, msg_id)
            break  # mo 1 lenh moi 1 luc

        elapsed = (datetime.now() - cycle_start).total_seconds()
        if elapsed > 5:
            logger.info(f"Chu ky quet xong trong {elapsed:.1f}s")

    except Exception as e:
        logger.error(f"Loi trong chu ky phan tich: {e}", exc_info=True)
        try:
            await notifier.send_error_notification(f"Loi chu ky: {str(e)[:400]}")
        except Exception:
            pass


# ----------------------------------------------------------------------
# Telegram handlers (deu kiem tra chat_id)
# ----------------------------------------------------------------------
async def cmd_balance(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update):
        return
    await update.message.reply_text(f"Virtual Balance: ${engine.balance:.2f}")


async def cmd_price(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update):
        return
    symbol = TOKEN_WATCHLIST[0][0]
    analysis = scanner.scan_token(symbol, "BINANCE", PRIMARY_INTERVAL, use_trend_filter=False)
    if analysis and analysis.close_price:
        await update.message.reply_text(
            f"Gia {clean_symbol(symbol)}: {format_price(analysis.close_price)}")
    else:
        await update.message.reply_text("Khong lay duoc gia luc nay.")


async def cmd_positions(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update):
        return
    if not engine.positions:
        await update.message.reply_text("Khong co lenh nao dang chay.")
        return
    pos = list(engine.positions.values())[0]
    direction = "🟢 LONG" if pos.is_long else "🔴 SHORT"
    await update.message.reply_html(
        f"<b>{direction} {clean_symbol(pos.symbol)}</b>\n"
        f"Entry: {format_price(pos.entry_price)}\n"
        f"TP: {format_price(pos.tp_price)} ({pos.tp_pct:.2f}%)\n"
        f"SL: {format_price(pos.sl_price)} ({pos.sl_pct:.2f}%)\n"
        f"Margin: ${pos.margin:.2f} | Lev: x{int(pos.leverage)}\n"
        f"🕐 {format_vn_time()} | {pos.interval}"
    )


async def cmd_status(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not _is_authorized(update):
        return
    if not engine.positions:
        await update.message.reply_text(f"Khong co lenh. Balance: ${engine.balance:.2f}")
        return
    pos = list(engine.positions.values())[0]
    direction = "🟢 LONG" if pos.is_long else "🔴 SHORT"
    analysis = scanner.scan_token(pos.symbol, "BINANCE", pos.interval, use_trend_filter=False)
    cur = analysis.close_price if analysis and analysis.close_price else 0.0
    pnl = engine.unrealized_pnl(pos, cur) if cur > 0 else 0.0
    sign = "+" if pnl >= 0 else "-"
    await update.message.reply_html(
        f"<b>{direction} {clean_symbol(pos.symbol)}</b>\n"
        f"Entry: {format_price(pos.entry_price)}\n"
        f"TP: {format_price(pos.tp_price)} ({pos.tp_pct:.2f}%)\n"
        f"SL: {format_price(pos.sl_price)} ({pos.sl_pct:.2f}%)\n"
        f"Gia hien tai: {format_price(cur) if cur > 0 else 'Dang tai...'}\n"
        f"PnL tam tinh: {sign}${abs(pnl):.2f}\n"
        f"Balance: ${engine.balance:.2f}"
    )


async def handle_text(update: Update, context: ContextTypes.DEFAULT_TYPE):
    """Tuong thich tin nhan kieu cu (Balance???, Gia ETH, ...)."""
    if not _is_authorized(update) or not update.message or not update.message.text:
        return
    text = update.message.text.strip().lower()
    if text in ("balance???", "balance", "so du"):
        await cmd_balance(update, context)
    elif text in ("gia eth", "gia"):
        await cmd_price(update, context)
    elif text in ("lenh hien tai", "positions"):
        await cmd_positions(update, context)
    elif text in ("tinh hinh hien tai", "status"):
        await cmd_status(update, context)


# ----------------------------------------------------------------------
# Job wrappers
# ----------------------------------------------------------------------
async def scan_job(context: ContextTypes.DEFAULT_TYPE):
    await run_analysis_cycle()


async def startup_job(context: ContextTypes.DEFAULT_TYPE):
    await notifier.send_startup_message()


# ----------------------------------------------------------------------
# Run modes
# ----------------------------------------------------------------------
async def run_once():
    logger.info("Che do: --once")
    initialize()
    await notifier.send_startup_message()
    await run_analysis_cycle()
    logger.info("Hoan thanh.")


async def run_test():
    logger.info("Che do: --test")
    initialize()
    await notifier.send_startup_message()
    symbol = TOKEN_WATCHLIST[0][0]
    analysis = scanner.scan_token(symbol, "BINANCE", PRIMARY_INTERVAL)
    if analysis:
        logger.info(f"Quet OK: {symbol} = {format_price(analysis.close_price)} "
                    f"| rec={analysis.recommendation} | trend={analysis.trend_bias}")
    else:
        logger.error("Khong quet duoc token. Kiem tra ket noi mang.")


def run_continuous():
    logger.info("Che do: Continuous (paper trading + Telegram polling)")
    initialize()
    app = notifier.app
    app.job_queue.run_once(startup_job, when=0)
    app.add_handler(CommandHandler("balance", cmd_balance))
    app.add_handler(CommandHandler("price", cmd_price))
    app.add_handler(CommandHandler("positions", cmd_positions))
    app.add_handler(CommandHandler("status", cmd_status))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_text))
    app.job_queue.run_repeating(scan_job, interval=SCAN_INTERVAL_SECONDS, first=1)
    logger.info(f"Bat dau lang nghe Telegram & quet moi {SCAN_INTERVAL_SECONDS}s...")
    app.run_polling()


def main():
    parser = argparse.ArgumentParser(description="Crypto Trading Bot")
    parser.add_argument("--once", action="store_true", help="Quet 1 lan roi thoat")
    parser.add_argument("--test", action="store_true", help="Gui tin nhan test")
    parser.add_argument("--backtest", action="store_true", help="Backtest chien luoc")
    args = parser.parse_args()

    if args.backtest:
        import backtest
        backtest.main()
        return

    if not validate_config():
        sys.exit(1)

    print(r"""
   ╔═══════════════════════════════════════════════╗
   ║    🤖 CRYPTO TRADING BOT v2.0                 ║
   ║    Pin Bar + Multi-TF + Risk Mgmt             ║
   ╚═══════════════════════════════════════════════╝
    """)

    if args.test:
        asyncio.run(run_test())
    elif args.once:
        asyncio.run(run_once())
    else:
        run_continuous()


if __name__ == "__main__":
    main()
