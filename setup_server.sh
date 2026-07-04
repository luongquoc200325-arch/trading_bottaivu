#!/bin/bash
set -e
echo "=== Files da upload ==="
ls ~/backtest_trading/

echo ""
echo "=== Tao venv ==="
cd ~/backtest_trading
python3 -m venv venv
echo "venv created OK"

echo ""
echo "=== Cai dat dependencies ==="
./venv/bin/pip install --upgrade pip -q
./venv/bin/pip install \
    requests \
    "pandas>=2.0.0,<2.2" \
    "numpy>=1.24.0,<2.0" \
    "pandas-ta==0.3.14b0" \
    python-dotenv \
    "python-telegram-bot[job-queue]>=21.0" \
    apscheduler \
    -q
echo "dependencies installed OK"

echo ""
echo "=== Kiem tra import ==="
./venv/bin/python -c "
import pandas, numpy, requests
print('pandas :', pandas.__version__)
print('numpy  :', numpy.__version__)
print('requests: OK')
try:
    import pandas_ta
    print('pandas_ta: OK')
except Exception as e:
    print('pandas_ta: WARNING -', e)
"

echo ""
echo "=== Tao .env tu template ==="
if [ ! -f .env ]; then
    cp .env.example .env
    echo ".env created from template"
else
    echo ".env already exists"
fi

echo ""
echo "=== Cau truc thu muc ==="
ls -la ~/backtest_trading/

echo ""
echo "=============================="
echo "SETUP HOAN TAT!"
echo "Buoc tiep theo:"
echo "  1. Chinh sua .env: nano ~/backtest_trading/.env"
echo "  2. Chay backtest:  ~/backtest_trading/venv/bin/python backtest_long.py --days 60 --min-vol 40"
echo "=============================="
