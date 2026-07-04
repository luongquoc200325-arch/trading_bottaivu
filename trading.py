"""
Paper Trading Engine.
Gom toan bo trang thai (balance, lenh dang mo, cooldown) vao 1 class,
luu/khoi phuc tu JSON, co quan tri rui ro (circuit breaker) va tinh phi.
"""

import csv
import json
import os
from datetime import datetime

from models import TokenAnalysis, Position
from config import (
    INITIAL_BALANCE,
    LEVERAGE,
    RISK_PER_TRADE_PCT,
    MAX_CONSECUTIVE_LOSSES,
    MAX_DAILY_DRAWDOWN_PCT,
    FEE_RATE,
    SIGNAL_COOLDOWN_SECONDS,
    STATE_FILE,
    TRADE_HISTORY_FILE,
)
from utils import logger, get_vn_time


class PaperTradingEngine:
    def __init__(self):
        self.balance: float = INITIAL_BALANCE
        self.positions: dict[int, Position] = {}     # message_id -> Position
        self.last_signal_time: dict[str, str] = {}    # symbol -> ISO time
        self.consecutive_losses: int = 0
        self.day_start_balance: float = INITIAL_BALANCE
        self.current_day: str = get_vn_time().strftime("%Y-%m-%d")
        self.load()

    # ------------------------------------------------------------------
    # Persistence
    # ------------------------------------------------------------------
    def load(self):
        if not os.path.exists(STATE_FILE):
            return
        try:
            with open(STATE_FILE, "r", encoding="utf-8") as f:
                d = json.load(f)
            self.balance = d.get("balance", INITIAL_BALANCE)
            self.positions = {
                int(k): Position.from_dict(v) for k, v in d.get("positions", {}).items()
            }
            self.last_signal_time = d.get("last_signal_time", {})
            self.consecutive_losses = d.get("consecutive_losses", 0)
            self.day_start_balance = d.get("day_start_balance", self.balance)
            self.current_day = d.get("current_day", self.current_day)
            logger.info(f"Khoi phuc state: balance=${self.balance:.2f}, {len(self.positions)} lenh mo")
        except Exception as e:
            logger.error(f"Loi doc state file: {e}")

    def save(self):
        try:
            d = {
                "balance": self.balance,
                "positions": {str(k): v.to_dict() for k, v in self.positions.items()},
                "last_signal_time": self.last_signal_time,
                "consecutive_losses": self.consecutive_losses,
                "day_start_balance": self.day_start_balance,
                "current_day": self.current_day,
            }
            tmp = STATE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(d, f, indent=2)
            os.replace(tmp, STATE_FILE)  # atomic
        except Exception as e:
            logger.error(f"Loi luu state: {e}")

    # ------------------------------------------------------------------
    # Risk gate
    # ------------------------------------------------------------------
    def _roll_day(self):
        today = get_vn_time().strftime("%Y-%m-%d")
        if today != self.current_day:
            self.current_day = today
            self.day_start_balance = self.balance
            self.consecutive_losses = 0
            logger.info(f"Ngay moi {today}: reset drawdown/streak. Balance dau ngay ${self.balance:.2f}")

    def can_open_new_trade(self) -> tuple[bool, str]:
        self._roll_day()
        if self.balance <= 0:
            return False, "Balance da chay (<= 0)"
        if self.positions:
            return False, "Dang co lenh mo"
        if self.consecutive_losses >= MAX_CONSECUTIVE_LOSSES:
            return False, f"Thua lien tiep {self.consecutive_losses} lenh -> dung"
        dd = (self.day_start_balance - self.balance) / self.day_start_balance * 100 if self.day_start_balance else 0
        if dd >= MAX_DAILY_DRAWDOWN_PCT:
            return False, f"Drawdown ngay {dd:.1f}% >= {MAX_DAILY_DRAWDOWN_PCT}%"
        return True, ""

    def in_cooldown(self, symbol: str) -> bool:
        last = self.last_signal_time.get(symbol)
        if not last:
            return False
        try:
            elapsed = (datetime.now() - datetime.fromisoformat(last)).total_seconds()
        except ValueError:
            return False
        return elapsed < SIGNAL_COOLDOWN_SECONDS

    # ------------------------------------------------------------------
    # Sizing & open/close
    # ------------------------------------------------------------------
    def compute_margin(self, sl_pct: float) -> float:
        """margin sao cho lo toi da = balance * risk%. loss = margin*lev*(sl_pct/100)."""
        if sl_pct <= 0:
            return 0.0
        max_loss = self.balance * (RISK_PER_TRADE_PCT / 100)
        denom = LEVERAGE * (sl_pct / 100)
        margin = max_loss / denom if denom > 0 else 0
        return min(margin, self.balance)

    def open_position(self, ta: TokenAnalysis, message_id: int) -> Position:
        pos = Position(
            symbol=ta.symbol,
            interval=ta.interval,
            is_long=ta.is_long,
            entry_price=ta.entry_price,
            sl_price=ta.sl_price,
            tp_price=ta.tp_price,
            sl_pct=ta.sl_pct,
            tp_pct=ta.tp_pct,
            margin=ta.margin,
            leverage=LEVERAGE,
            opened_at=datetime.now().isoformat(),
            message_id=message_id,
        )
        self.positions[message_id] = pos
        self.last_signal_time[ta.symbol] = datetime.now().isoformat()
        self.save()
        return pos

    def _fees(self, pos: Position) -> float:
        notional = pos.margin * pos.leverage
        return notional * FEE_RATE * 2  # vao + ra

    def unrealized_pnl(self, pos: Position, current_price: float) -> float:
        roe = ((current_price - pos.entry_price) if pos.is_long
               else (pos.entry_price - current_price)) / pos.entry_price
        return pos.margin * pos.leverage * roe - self._fees(pos)

    def check_close(self, pos: Position, current_price: float) -> tuple[bool, str, float]:
        """Tra ve (closed, ket_qua, pnl) neu cham TP/SL."""
        hit_tp = (current_price >= pos.tp_price) if pos.is_long else (current_price <= pos.tp_price)
        hit_sl = (current_price <= pos.sl_price) if pos.is_long else (current_price >= pos.sl_price)
        if not (hit_tp or hit_sl):
            return False, "", 0.0

        exit_price = pos.tp_price if hit_tp else pos.sl_price
        roe = ((exit_price - pos.entry_price) if pos.is_long
               else (pos.entry_price - exit_price)) / pos.entry_price
        pnl = pos.margin * pos.leverage * roe - self._fees(pos)

        self.balance += pnl
        if pnl >= 0:
            self.consecutive_losses = 0
        else:
            self.consecutive_losses += 1

        self._record_history(pos, exit_price, pnl, "TP" if hit_tp else "SL")
        self.positions.pop(pos.message_id, None)
        self.save()
        result = "Chot loi" if hit_tp else "Cat lo"
        return True, result, pnl

    def _record_history(self, pos: Position, exit_price: float, pnl: float, reason: str):
        try:
            new = not os.path.exists(TRADE_HISTORY_FILE)
            with open(TRADE_HISTORY_FILE, "a", newline="", encoding="utf-8") as f:
                w = csv.writer(f)
                if new:
                    w.writerow(["closed_at", "symbol", "side", "entry", "exit",
                                "reason", "pnl", "balance_after"])
                w.writerow([
                    datetime.now().isoformat(), pos.symbol,
                    "LONG" if pos.is_long else "SHORT",
                    f"{pos.entry_price:.4f}", f"{exit_price:.4f}",
                    reason, f"{pnl:.4f}", f"{self.balance:.4f}",
                ])
        except Exception as e:
            logger.error(f"Loi ghi lich su lenh: {e}")
