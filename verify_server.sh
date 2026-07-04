#!/bin/bash
cd ~/backtest_trading

echo "=== VERIFY IMPORTS ==="
./venv/bin/python - << 'PYEOF'
import pandas, numpy, requests
try:
    import dotenv
    print("dotenv: OK")
except:
    print("dotenv: missing")
print("pandas:", pandas.__version__)
print("numpy:", numpy.__version__)
print("requests: OK")
print("ALL IMPORTS OK")
PYEOF

echo ""
echo "=== SETUP .env ==="
if [ ! -f .env ]; then
    cp .env.example .env
    echo ".env created from template"
else
    echo ".env already exists"
fi

echo ""
echo "=== FINAL STRUCTURE ==="
ls -la ~/backtest_trading/

echo ""
echo "=============================="
echo "DEPLOY HOAN TAT!"
echo ""
echo "Buoc tiep theo:"
echo "  1. Edit .env: nano ~/backtest_trading/.env"
echo "     - TELEGRAM_BOT_TOKEN=<token>"
echo "     - TELEGRAM_CHAT_ID=<chat_id>"
echo ""
echo "  2. Chay backtest:"
echo "     cd ~/backtest_trading"
echo "     ./venv/bin/python backtest_long.py --days 60 --min-vol 40 --tf 1h"
echo ""
echo "  3. Chay paper trading bot:"
echo "     ./venv/bin/python main.py"
echo ""
echo "  4. Chay voi PM2:"
echo "     pm2 start ./venv/bin/python --name backtest-bot -- main.py"
echo "=============================="
