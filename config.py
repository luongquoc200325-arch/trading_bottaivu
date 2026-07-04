"""
Configuration cho Crypto Trading Bot.
Tat ca "magic number" cua chien luoc, risk va he thong duoc gom ve day.

IMPROVEMENTS v2:
- RSI filter no noi (45/55 thay 40/60) de giu nhieu co hoi hon
- ATR SL multiplier tang 1.0 -> 1.2 (SL thuc te hon, it bi stop sweep)
- RR ratio tang 2.0 -> 2.5 (profit factor tot hon)
- Volume spike multiplier giam 1.2 -> 1.1 (phu hop nen 1m)
- BB Squeeze parameters them vao
- Multi-symbol watchlist: them BTC, SOL de backtest phong phu
"""

import os
from dotenv import load_dotenv

load_dotenv()


def _f(name: str, default: float) -> float:
    try:
        return float(os.getenv(name, default))
    except (TypeError, ValueError):
        return float(default)


def _i(name: str, default: int) -> int:
    try:
        return int(float(os.getenv(name, default)))
    except (TypeError, ValueError):
        return int(default)


# ========================================
# API Keys & Credentials
# ========================================
TELEGRAM_BOT_TOKEN = os.getenv("TELEGRAM_BOT_TOKEN", "")
TELEGRAM_CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")

# ========================================
# Scanner Settings
# ========================================
SCAN_INTERVAL_SECONDS = _i("SCAN_INTERVAL_SECONDS", 15)

# Token watchlist: (symbol, exchange). symbol ket thuc ".P" => Binance Futures.
TOKEN_WATCHLIST = [
    # ============================================================
    # v5 FINAL — Walk-Forward Verified (Year1 + Year2 both profitable)
    # Test: 2Y (730d) + split Year1/Year2 + param sensitivity
    # Tieu chi: PF > 1.0 ca Year1 AND Year2 + >= 20 lenh
    # ============================================================

    # === GOLD STANDARD: Profitable trong CA Year1 (24-25) VA Year2 (25-26) ===
    ("XRPUSDT",  "BINANCE"),  # Y1:PF 1.36 | Y2:PF 2.05 | 2Y:PF 1.80 | 46 lenh
    ("ETHUSDT",  "BINANCE"),  # Y1:PF 1.04 | Y2:PF 1.69 | 2Y:PF 1.37 | 60 lenh | param robust
    ("TLMUSDT",  "BINANCE"),  # Y1:PF 1.54 | Y2:PF 1.46 | 2Y:PF 1.57 | 32 lenh

    # === HIGH CONVICTION (du data 1Y+, PF > 1.3, nhung token moi nen khong co Y1) ===
    ("ENAUSDT",  "BINANCE"),  # 2Y:PF 2.36 | 25 lenh | WR 48% (launched 2024)
    ("UNIUSDT",  "BINANCE"),  # 2Y:PF 1.51 | 33 lenh | WR 36%
    ("FILUSDT",  "BINANCE"),  # 2Y:PF 1.31 | 42 lenh | WR 36%
    ("PAXGUSDT", "BINANCE"),  # 2Y:PF 1.89 | 20 lenh | WR 45% (gold-backed, stable)

    # === BLACKLIST: CONFIRMED NO EDGE ===
    # BTCUSDT:  Y1:0.89 | Y2:0.85 | CONSISTENTLY BAD
    # SOLUSDT:  Y1:0.52 | Y2:1.06 | INCONSISTENT
    # LTCUSDT:  2Y PF 0.77
    # LINKUSDT: 2Y PF 0.65
    # AVAXUSDT: 2Y PF 0.64
    # ADAUSDT:  2Y PF 0.34
    # SUIUSDT:  2Y PF 0.38
    # DOGEUSDT: Y1 PF 0.80 (no edge in Year1)
]

# Khung dua tin hieu chinh (v3: 1h - tot nhat cho Pin Bar @ BB strategy)
PRIMARY_INTERVAL = os.getenv("PRIMARY_INTERVAL", "1h")

# Cac khung trend (phai lon hon PRIMARY_INTERVAL)
TREND_INTERVALS = ["4h", "1d"]

# Binance interval hop le
BINANCE_INTERVALS = {"1m", "3m", "5m", "15m", "30m", "1h", "2h", "4h", "1d"}

# ========================================
# Chien luoc - tham so (v2 tuned)
# ========================================
STRATEGY = {
    # Bollinger Bands
    "bb_length": 20,
    "bb_std": 2.0,

    # Pin Bar: ty le rau nen toi thieu so voi range
    "pinbar_wick_ratio": 0.50,

    # So nen lui ve de tim pinbar da hinh thanh (1 = chi nen hien tai)
    "lookback_candles": 2,

    # Do doc BBM toi thieu/toi da (%) qua 3 nen
    "slope_long_min": -0.08,   # LONG: cho phep slope >= gia tri nay
    "slope_short_max": 0.08,   # SHORT: cho phep slope <= gia tri nay

    # --- Bo loc xac nhan (multi-indicator) ---
    "rsi_length": 14,
    "rsi_long_max": 45,    # (v2: tang tu 40) - LONG: RSI <= 45 (vung qua ban mo rong)
    "rsi_short_min": 55,   # (v2: giam tu 60) - SHORT: RSI >= 55 (vung qua mua mo rong)

    "adx_length": 14,
    "adx_max": 45,         # Bo qua khi xu huong qua manh

    "volume_ma_length": 20,
    "volume_spike_mult": 1.1,  # (v2: giam tu 1.2) phu hop nen 1m nho hon

    # --- Stop loss / Take profit ---
    "atr_length": 14,
    "atr_sl_mult": 2.0,    # (v3: tang tu 1.2) SL rong hon -> cost/SL ratio tot hon voi x10 lev
    "rr_ratio": 3.0,       # (v3: tang tu 2.5) TP lon hon de bu chi phi

    # --- Trend filter (cac khung lon) ---
    "trend_ema_length": 50,

    # --- BB Squeeze detection (moi trong v2) ---
    "squeeze_lookback": 20,    # So nen de tinh trung binh BB width
    "squeeze_threshold": 0.85, # BB width hien tai < avg * threshold = squeeze
}

# ========================================
# Risk / Paper Trading
# ========================================
LEVERAGE = _f("LEVERAGE", 10)              # Giam tu x50 -> x10: SL/TP lon hon, cost/SL ratio tot hon
INITIAL_BALANCE = _f("INITIAL_BALANCE", 100.0)
RISK_PER_TRADE_PCT = _f("RISK_PER_TRADE_PCT", 5.0)  # 5% moi lenh (tuong duong risk tuyet doi tuong tu)
MAX_CONSECUTIVE_LOSSES = _i("MAX_CONSECUTIVE_LOSSES", 4)
MAX_DAILY_DRAWDOWN_PCT = _f("MAX_DAILY_DRAWDOWN_PCT", 25.0)
FEE_RATE = _f("FEE_RATE", 0.0004)           # 0.04% maker/taker Binance Futures
SLIPPAGE_RATE = _f("SLIPPAGE_RATE", 0.0003) # 0.03% slippage moi fill (thuc te ~0.02-0.05%)

# Cooldown sau khi gui 1 tin hieu cho cung symbol (giay)
SIGNAL_COOLDOWN_SECONDS = 60

# File luu trang thai paper trading
STATE_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "state.json")
TRADE_HISTORY_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "trade_history.csv")

# ========================================
# Telegram Message Settings
# ========================================
MAX_MESSAGE_LENGTH = 4096
SEND_DELAY_SECONDS = 1.5
