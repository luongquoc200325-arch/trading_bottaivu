#!/bin/bash
echo "=========================================="
echo "  SERVER HEALTH CHECK - $(date)"
echo "=========================================="

echo ""
echo "--- RAM ---"
free -h

echo ""
echo "--- CPU / LOAD ---"
uptime
cat /proc/cpuinfo | grep "model name" | head -1

echo ""
echo "--- TOP 15 PROCESSES BY RAM ---"
printf "%-10s %-8s %-8s %-8s %s\n" "USER" "CPU%" "MEM%" "RSS(MB)" "COMMAND"
echo "--------------------------------------------------------------"
ps aux --sort=-%mem | tail -n +2 | head -15 | while read user pid cpu mem vsz rss tty stat start time cmd rest; do
    rss_mb=$(echo "scale=1; $rss/1024" | bc 2>/dev/null || echo "$rss")
    printf "%-10s %-8s %-8s %-8s %s\n" "$user" "$cpu" "$mem" "${rss_mb}" "$cmd"
done

echo ""
echo "--- PYTHON PROCESSES ---"
ps aux | grep python | grep -v grep | while read user pid cpu mem vsz rss tty stat start time cmd rest; do
    rss_mb=$(echo "scale=1; $rss/1024" | bc 2>/dev/null || echo "$rss")
    echo "  PID=$pid  CPU=$cpu%  MEM=${rss_mb}MB  CMD=$cmd"
done

echo ""
echo "--- DISK ---"
df -h /

echo ""
echo "--- SWAP USAGE ---"
swapon --show 2>/dev/null || echo "No swap configured"
free -h | grep Swap

echo ""
echo "--- NETWORK CONNECTIONS ---"
ss -tp 2>/dev/null | grep -E "ESTAB|LISTEN" | head -20

echo ""
echo "--- BACKTEST_TRADING FOLDER ---"
ls -lh ~/backtest_trading/ 2>/dev/null | head -20
du -sh ~/backtest_trading/ 2>/dev/null

echo ""
echo "--- ANYTHING RUNNING IN BACKGROUND (screen/tmux/nohup) ---"
screen -ls 2>/dev/null || echo "No screen sessions"
tmux ls 2>/dev/null || echo "No tmux sessions"
ls /proc/*/fd 2>/dev/null | xargs -I{} dirname {} 2>/dev/null | xargs -I{} cat {}/comm 2>/dev/null | sort | uniq -c | sort -rn | head -10

echo ""
echo "--- PM2 STATUS ---"
pm2 status 2>/dev/null || echo "PM2 not running / not installed"

echo ""
echo "=========================================="
echo "  SUMMARY"
echo "=========================================="
TOTAL=$(free -m | awk '/^Mem:/{print $2}')
USED=$(free -m | awk '/^Mem:/{print $3}')
AVAIL=$(free -m | awk '/^Mem:/{print $7}')
LOAD=$(uptime | awk -F'load average:' '{print $2}' | cut -d',' -f1 | tr -d ' ')
echo "  RAM: ${USED}MB / ${TOTAL}MB (Available: ${AVAIL}MB)"
echo "  Load (1min): $LOAD"

if [ "$AVAIL" -lt 500 ]; then
    echo "  ⚠️  WARNING: Available RAM < 500MB!"
elif [ "$AVAIL" -lt 1000 ]; then
    echo "  ⚡ CAUTION: Available RAM < 1GB"
else
    echo "  ✅ RAM OK"
fi

LOAD_INT=$(echo "$LOAD" | cut -d'.' -f1)
if [ "$LOAD_INT" -ge 4 ]; then
    echo "  ⚠️  WARNING: CPU Load cao!"
else
    echo "  ✅ CPU Load OK"
fi
echo "=========================================="
