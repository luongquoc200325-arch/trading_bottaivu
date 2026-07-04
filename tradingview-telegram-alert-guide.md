# Hướng dẫn: Tự động báo tín hiệu Indicator về Telegram

> Tổng hợp đầy đủ cách đưa tín hiệu từ indicator (Pine Script / TradingView) hoặc tự tính bằng API sàn (Binance/Bybit) để **alert token sắp về vùng mua** → gửi thẳng về **Telegram**.

---

## Mục lục
1. [TradingView có API không?](#1-tradingview-có-api-không)
2. [Luồng tổng quát](#2-luồng-tổng-quát)
3. [Hướng A — Giữ Pine Script + Webhook](#3-hướng-a--giữ-pine-script--webhook)
4. [Hướng B — Tự tính bằng API sàn (khuyên dùng)](#4-hướng-b--tự-tính-bằng-api-sàn-khuyên-dùng)
5. [Binance API](#5-binance-api)
6. [Bybit API](#6-bybit-api)
7. [Lớp trừu tượng đa sàn](#7-lớp-trừu-tượng-đa-sàn)
8. [Gửi Telegram](#8-gửi-telegram)
9. [Chạy nền bằng systemd trên EC2](#9-chạy-nền-bằng-systemd-trên-ec2)
10. [So sánh & chọn hướng](#10-so-sánh--chọn-hướng)
11. [Checklist & lưu ý quan trọng](#11-checklist--lưu-ý-quan-trọng)

---

## 1. TradingView có API không?

TradingView **không có API công khai** kiểu REST để lấy dữ liệu giá hoặc đặt lệnh trực tiếp như các sàn. Nhưng họ cung cấp:

| Thứ TradingView cung cấp | Mục đích |
|---|---|
| **Webhook qua Alert** (Pine Script `alert()`) | Bắn tín hiệu (POST JSON) ra server của bạn → phổ biến nhất để auto-trade / auto-alert. **Cần gói Pro trở lên.** |
| **Lightweight Charts** | Thư viện vẽ chart nhẹ, open-source, miễn phí. |
| **Charting Library / Advanced Charts** | Chart mạnh, cần đăng ký xin; bạn tự cấp dữ liệu qua chuẩn UDF. |
| **Widgets** | Chèn nhanh chart/ticker vào website. |
| **Broker Integration API** | Dành cho sàn/broker tích hợp, không phải cho cá nhân. |

**KHÔNG có:** API chính thức để cá nhân lấy lịch sử/real-time giá tự do. (Có thư viện không chính thức như `tvdatafeed`, `tradingview-ta` nhưng dễ bị chặn, không ổn định, vi phạm ToS.)

> ⚠️ TradingView **không gửi thẳng vào Telegram được** — luôn cần 1 "trạm trung chuyển" (webhook receiver).

---

## 2. Luồng tổng quát

```
Indicator (Pine Script) → Alert + Webhook → server nhỏ trên EC2 → gửi Telegram
```

Hoặc bỏ hẳn TradingView:

```
API sàn (Binance/Bybit) → tự tính indicator bằng Python → quét nhiều token → gửi Telegram
```

---

## 3. Hướng A — Giữ Pine Script + Webhook

### 3.1. Cho indicator phát tín hiệu — alert "sắp về vùng mua"

Thay vì alert khi *chạm* tín hiệu, alert khi giá **cách vùng mua X%** (pre-alert, "sắp về vùng"):

```pine
//@version=5
indicator("My Signal", overlay=true)

buyZone  = <công thức vùng mua của bạn>          // ví dụ: lower band, support, EMA...
nearZone = close > buyZone and close <= buyZone * 1.02   // còn cách ≤ 2%

if nearZone
    alert('{"ticker":"' + syminfo.ticker + '","msg":"sắp về vùng mua","price":"' + str.tostring(close) + '","tf":"' + timeframe.period + '"}', alert.freq_once_per_bar)
```

- `alert.freq_once_per_bar_close` → chỉ báo khi nến đóng (tránh spam tín hiệu lặp).
- `alert.freq_once_per_bar` → báo ngay khi chạm (real-time hơn).
- Nên xuất **JSON** để server dễ parse.

### 3.2. Tạo Alert trên TradingView (cần Pro+)

1. Mở chart có indicator → click chuông **Create Alert**.
2. Condition: chọn indicator → `Any alert() function call`.
3. Tab **Notifications** → bật **Webhook URL** → điền:
   ```
   http://<IP_EC2>:8080/tv?key=mot_chuoi_bi_mat
   ```
4. Message để trống (đã có JSON từ `alert()`).

> **Hạn chế lớn:** mỗi alert chỉ gắn 1 chart/1 token. Theo dõi 50 token = tạo 50 alert tay, lại bị giới hạn số alert theo gói. Cồng kềnh nếu muốn quét cả thị trường → đây là lý do nên cân nhắc **Hướng B**.

### 3.3. Webhook receiver (FastAPI)

```python
# ~/tv-webhook/app.py
import os, requests
from fastapi import FastAPI, Request

BOT_TOKEN = os.environ["TV_BOT_TOKEN"]   # token từ @BotFather
CHAT_ID   = os.environ["TV_CHAT_ID"]     # chat/group/topic id
SECRET    = os.environ.get("TV_SECRET", "")

app = FastAPI()

def send_telegram(text):
    requests.post(
        f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage",
        json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"},
        timeout=10,
    )

@app.post("/tv")
async def tv(req: Request):
    if SECRET and req.query_params.get("key") != SECRET:
        return {"ok": False}, 403
    data = await req.json()
    msg = (
        f"🔔 <b>{data.get('msg','SIGNAL')}</b>\n"
        f"Token: <code>{data.get('ticker','?')}</code>\n"
        f"Giá: {data.get('price','?')}\n"
        f"TF: {data.get('tf','?')}"
    )
    send_telegram(msg)
    return {"ok": True}
```

Chạy thử:
```bash
cd ~/tv-webhook
python3 -m venv venv && ./venv/bin/pip install fastapi uvicorn requests
TV_BOT_TOKEN=xxx TV_CHAT_ID=yyy ./venv/bin/uvicorn app:app --host 0.0.0.0 --port 8080
```

---

## 4. Hướng B — Tự tính bằng API sàn (khuyên dùng) ✅

Viết lại logic indicator bằng **Python**, kéo nến từ sàn, tự quét **hàng trăm token** một lúc → token nào sắp về vùng thì bắn Telegram. Chạy ngay trên EC2 sẵn có.

**Ưu điểm:**
- API sàn **miễn phí, không cần API key** cho dữ liệu giá (chỉ cần key nếu đặt lệnh).
- Quét toàn bộ cặp USDT (vài trăm token) trong 1 vòng lặp — **không giới hạn alert** như TradingView.
- Tự định nghĩa "sắp về vùng" tùy ý (theo %, theo ATR, theo số nến...).
- **Không cần gói TradingView trả phí.**

**Khung sườn chung:**
```python
def indicator_buy_zone(df):
    # 👉 chép lại đúng công thức Pine của bạn
    # ví dụ EMA / RSI / Bollinger band dưới / support...
    ...
    return buy_zone_price

def scan(symbols, source="binance"):
    for s in symbols:
        df = get_klines(s, source=source)
        zone  = indicator_buy_zone(df)
        price = df["close"].iloc[-1]
        if zone < price <= zone * 1.02:          # còn cách ≤ 2% → "sắp về vùng"
            send_telegram(f"⚠️ {s} sắp về vùng mua: giá {price}, vùng {zone}")
```

Cho chạy lặp bằng **systemd timer / cron** mỗi 1–5 phút.

> 💡 Định nghĩa "sắp về vùng" chính xác hơn nên dùng **ATR** thay vì %:
> `if price - zone <= 0.5 * atr:` → khoảng cách tương đối theo biến động thật của từng token.

---

## 5. Binance API

- **REST kline:** `GET /api/v3/klines` — không cần key (cái chính).
- **Danh sách cặp:** `GET /api/v3/exchangeInfo` — lấy tất cả cặp USDT để quét.
- **WebSocket** nếu muốn real-time (REST + cron mỗi 1–5 phút thường là đủ).

```python
import requests, pandas as pd

def get_klines_binance(symbol, interval="1h", limit=200):
    r = requests.get("https://api.binance.com/api/v3/klines",
                     params={"symbol": symbol, "interval": interval, "limit": limit})
    df = pd.DataFrame(r.json(), columns=range(12))
    df["close"] = df[4].astype(float)
    df["high"]  = df[2].astype(float)
    df["low"]   = df[3].astype(float)
    df["open"]  = df[1].astype(float)
    df["volume"]= df[5].astype(float)
    return df
```

---

## 6. Bybit API

API v5, miễn phí, kéo nến không cần key.

- **REST kline:** `GET https://api.bybit.com/v5/market/kline`
- **Danh sách cặp:** `GET /v5/market/instruments-info?category=spot`
- **WebSocket** real-time nếu cần.

Khác Binance vài chỗ:
- Phải truyền `category`: `spot`, `linear` (USDT perp), `inverse`.
- `interval` dùng số phút: `1, 5, 15, 60, 240, D` (không phải `"1h"`).
- Kết quả nằm trong `result.list`, **sắp xếp mới → cũ** (ngược Binance) → phải `reverse`.

```python
import requests, pandas as pd

def get_klines_bybit(symbol, interval="60", limit=200, category="spot"):
    r = requests.get("https://api.bybit.com/v5/market/kline",
                     params={"category": category, "symbol": symbol,
                             "interval": interval, "limit": limit})
    rows = r.json()["result"]["list"][::-1]   # đảo lại cũ → mới
    df = pd.DataFrame(rows, columns=["ts","open","high","low","close","volume","turnover"])
    for c in ["open","high","low","close","volume"]:
        df[c] = df[c].astype(float)
    return df
```

Phần còn lại (tính vùng mua, quét, gửi Telegram) **giống hệt** Binance — chỉ thay hàm lấy nến.

---

## 7. Lớp trừu tượng đa sàn

Viết hàm lấy giá "trừu tượng" để dễ đổi/kết hợp nhiều sàn:

```python
def get_klines(symbol, source="binance", **kw):
    if source == "binance":
        return get_klines_binance(symbol, **kw)
    if source == "bybit":
        return get_klines_bybit(symbol, **kw)
    raise ValueError(f"unknown source: {source}")
```

→ Token không có trên Binance thì fallback sang Bybit; token chỉ có trên **DEX** thì lấy từ **DexScreener / GeckoTerminal API**.

---

## 8. Gửi Telegram

Tạo bot qua **@BotFather** → lấy `BOT_TOKEN`.
Lấy `CHAT_ID`: nhắn cho bot 1 tin → mở `https://api.telegram.org/bot<TOKEN>/getUpdates` → lấy `chat.id`.

```python
import requests

def send_telegram(text, bot_token, chat_id, thread_id=None):
    payload = {"chat_id": chat_id, "text": text, "parse_mode": "HTML"}
    if thread_id:                       # nếu muốn đẩy vào TOPIC trong group
        payload["message_thread_id"] = thread_id
    requests.post(f"https://api.telegram.org/bot{bot_token}/sendMessage",
                  json=payload, timeout=10)
```

---

## 9. Chạy nền bằng systemd trên EC2

### 9.1. Webhook receiver (Hướng A)

```ini
# /etc/systemd/system/tv-webhook.service
[Unit]
Description=TradingView webhook -> Telegram
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/tv-webhook
Environment=TV_BOT_TOKEN=xxx
Environment=TV_CHAT_ID=yyy
Environment=TV_SECRET=mot_chuoi_bi_mat
ExecStart=/home/ubuntu/tv-webhook/venv/bin/uvicorn app:app --host 0.0.0.0 --port 8080
Restart=always

[Install]
WantedBy=multi-user.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now tv-webhook.service
```

### 9.2. Scanner định kỳ (Hướng B)

```ini
# /etc/systemd/system/scanner.service
[Unit]
Description=Indicator scanner -> Telegram
After=network.target

[Service]
User=ubuntu
WorkingDirectory=/home/ubuntu/scanner
ExecStart=/home/ubuntu/scanner/venv/bin/python scan.py
```

```ini
# /etc/systemd/system/scanner.timer
[Unit]
Description=Run scanner every 5 minutes

[Timer]
OnBootSec=1min
OnUnitActiveSec=5min

[Install]
WantedBy=timers.target
```

```bash
sudo systemctl daemon-reload
sudo systemctl enable --now scanner.timer
```

---

## 10. So sánh & chọn hướng

| Tiêu chí | Hướng A (TradingView Webhook) | Hướng B (API sàn) |
|---|---|---|
| Giữ nguyên Pine Script | ✅ (không phải viết lại) | ❌ (phải dịch sang Python) |
| Quét nhiều token | ❌ (mỗi token 1 alert, giới hạn theo gói) | ✅ (vài trăm token/lần quét) |
| Cần gói trả phí | ✅ Pro+ | ❌ Free |
| "Sắp về vùng" (pre-alert) | Được, nhưng thủ công | Linh hoạt, theo % hoặc ATR |
| Token DEX (không lên sàn CEX) | Tùy chart có trên TV | Cần DexScreener/GeckoTerminal |
| Độ phức tạp setup | Thấp | Trung bình (phải dịch indicator) |

**Sàn nào cũng kéo giá free được** (Binance, Bybit, OKX, hay DEX). Cái quyết định **không phải là sàn**, mà là **công thức indicator của bạn** — phải dịch chính xác sang Python.

---

## 11. Checklist & lưu ý quan trọng

- [ ] **Port EC2:** Security Group cho phép inbound port (8080) — whitelist [IP webhook của TradingView](https://www.tradingview.com/support/solutions/43000529348/) cho an toàn, hoặc tạm `0.0.0.0/0` khi test.
- [ ] **Bảo mật webhook:** endpoint công khai = ai biết URL cũng gọi được → dùng `?key=secret` hoặc whitelist IP. Lý tưởng: **domain + HTTPS** (TradingView khuyến nghị HTTPS), đặt nginx reverse proxy phía trước.
- [ ] **Gói TradingView:** Webhook chỉ có từ **Pro** trở lên. Free không gửi webhook được.
- [ ] **Rate limit sàn:** Binance/Bybit đều thoải mái cho REST, nhưng quét vài trăm token nên thêm delay nhỏ / chạy theo batch để tránh bị 429.
- [ ] **Dịch indicator chuẩn:** kiểm tra kỹ chỉ báo cơ bản (EMA, RSI, Bollinger...) — chú ý cách tính của Pine (ví dụ RMA cho RSI/ATR) để khớp số với TradingView.
- [ ] **Token DEX:** nếu token chỉ có trên DEX → dùng DexScreener / GeckoTerminal API thay vì CEX.
- [ ] **Chống spam alert:** lưu trạng thái (đã báo token X rồi thì cooldown N phút) để không bắn lặp mỗi vòng quét.

---

## Bước tiếp theo

Để dịch indicator sang Python (Hướng B) hoặc chốt webhook (Hướng A), cần biết **indicator của bạn xác định "vùng mua" bằng gì**:
EMA/SMA cross? RSI quá bán? Bollinger/Keltner band dưới? Support–resistance? Pivot? Hay logic riêng?

👉 **Paste nguyên đoạn Pine Script** → sẽ dịch sang Python chạy với Binance/Bybit, kèm phần quét đa token + định nghĩa "sắp về vùng" (theo % hoặc ATR) + gửi Telegram hoàn chỉnh.
