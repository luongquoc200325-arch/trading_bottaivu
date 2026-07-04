# Crypto Trading Bot v2.0

Bot quet **ETHUSDT.P** (futures, khung 1m), tim **Pin Bar reversal tai bien Bollinger Band**,
loc bang **xu huong da khung (15m/1h) + RSI + ADX + Volume**, dat **SL theo MAX(rau pinbar, ATR)**
va **TP = rui ro x R:R (2.0)**. Mo phong paper trading + gui tin hieu qua Telegram.

> Da **bo hoan toan AI/Gemini**. Quyet dinh vao lenh thuan tuy theo logic ky thuat.

## Cai dat

```bash
pip install -r requirements.txt
cp .env.example .env      # roi dien TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
```

> Luu y: phai dung `numpy < 2.0` (da pin trong requirements) vi `pandas-ta` con import `from numpy import NaN`.

## Chay

```bash
python main.py             # Chay lien tuc (paper trading + Telegram)
python main.py --once      # Quet 1 lan roi thoat
python main.py --test      # Test ket noi + quet thu
python main.py --backtest  # Backtest tren du lieu lich su Binance
python backtest.py --no-trend --limit 1000   # Backtest, tat loc da khung
pytest -q                  # Chay unit test
```

## Lenh Telegram
`/balance` · `/price` · `/positions` · `/status`
(van nhan duoc tin nhan kieu cu: `Balance???`, `Gia ETH`, `Lenh hien tai`, `Tinh hinh hien tai`)
Chi tai khoan dung `TELEGRAM_CHAT_ID` moi duoc phan hoi.

## Cau truc

| File | Vai tro |
|---|---|
| `config.py` | Toan bo tham so chien luoc / risk / he thong |
| `strategy.py` | **Logic thuan** (indicators, pinbar, signal) — backtest & test dung chung |
| `scanner.py` | I/O Binance (co retry), goi `strategy`, dung `TokenAnalysis` |
| `trading.py` | Paper trading engine: balance, sizing, TP/SL, phi, circuit breaker, persist state |
| `telegram_bot.py` | Gui tin hieu / startup / loi |
| `main.py` | Wiring, scheduler, command handler (whitelist chat_id) |
| `backtest.py` | Backtest chien luoc (khong leak tuong lai) |
| `models.py` | Dataclasses: `TokenAnalysis`, `Position` |
| `tests/` | Unit test cho `strategy.py` |

## Quan tri rui ro (config / .env)
- `LEVERAGE=50`, `RISK_PER_TRADE_PCT=10` (lo toi da 10% balance/lenh).
- `MAX_CONSECUTIVE_LOSSES=4` va `MAX_DAILY_DRAWDOWN_PCT=25` → dung trade khi cham nguong.
- Tinh ca `FEE_RATE` (phi 2 chieu) vao PnL.
- State luu o `state.json`, lich su lenh o `trade_history.csv` → song qua restart.

## Files sinh ra khi chay
`state.json`, `trade_history.csv`, `logs/` — nen them vao `.gitignore` cung voi `.env`.

⚠️ **Day khong phai loi khuyen tai chinh. Leverage 50x rat rui ro. DYOR!**
