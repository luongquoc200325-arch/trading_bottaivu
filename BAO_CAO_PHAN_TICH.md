# Báo cáo phân tích & backtest — Crypto Trading Bot (ETH)

> Tài liệu này phân tích bot tín hiệu crypto gốc, mô tả bản refactor, và — quan trọng nhất —
> trình bày kết quả backtest chứng minh **chiến lược hiện tại không nên chạy tiền thật**.
> Ngày thực hiện: 2026-06-23. Đối tượng: ETHUSDT.P (Binance Futures).

---

## 0. Kết luận nhanh (đọc cái này trước)

- Sau khi sửa sạch code và backtest đầy đủ, **không một cấu hình nào trong ~190 tổ hợp tham số có lãi trên 90 ngày** — với CẢ hai họ chiến lược (bắt đảo chiều và theo xu hướng), trên mọi khung (1m/3m/15m/1h).
- Có một khoảnh khắc "bẫy": backtest **30 ngày gần nhất** trên 3m cho **+7.7%**. Nhưng khi mở rộng ra **90 ngày** thì sập về **‑1.7%** → đó chỉ là **may mắn của một tháng (overfitting)**, không phải lợi thế thật.
- **Không phải lỗi code, không phải sai tham số.** Đây là thực tế: chỉ báo kỹ thuật đơn giản + đòn bẩy cao + phí giao dịch ở khung ngắn ≈ "đồng xu trừ phí".
- **Khuyến nghị: KHÔNG chạy tiền thật.** Dùng làm công cụ học/cảnh báo, hoặc đổi hẳn cách tiếp cận (xem mục 5).

---

## 1. Phân tích code gốc

Bot gốc được mô tả là "Crypto **AI** Agent" dùng "**TradingView**" + "**Gemini AI**". Thực tế:

### 1.1. Sai lệch tên gọi (nghiêm trọng)
- **"AI" không hề được dùng.** `GeminiAnalyzer` được khởi tạo, bắt buộc `GOOGLE_API_KEY`, nhưng **không bao giờ được gọi** trong vòng lặp thật (`send_signal(token_analysis, None)`). Quyết định vào lệnh thuần túy từ logic Pin Bar.
- **"TradingViewScanner" thực ra gọi Binance API.** Tham số `exchange` bị bỏ qua (hard-code `"BINANCE"`).

### 1.2. Lỗi & rủi ro
| Loại | Vấn đề |
|---|---|
| Dependencies | `requirements.txt` thiếu `pandas`/`pandas-ta`/`requests` (đang dùng), thừa `tradingview-ta` (không dùng) |
| Rủi ro | **Đòn bẩy 200x hard-code**; balance ảo có thể âm; không có giới hạn thua liên tiếp/drawdown |
| Vận hành | Quét mỗi **5 giây** dù cooldown 60s (lãng phí); **không lưu trạng thái** (restart mất sạch balance + lệnh) |
| Bảo mật | Handler Telegram **không kiểm tra `chat_id`** → ai nhắn cũng xem được balance/lệnh |
| Code | Field trùng (`bb_mid` vs `bb_middle`); nhiều field khai báo nhưng không tính; `pass` thừa; state toàn cục; magic number rải rác |
| Dữ liệu | Lệnh test/`Giá ETH` quét `ETHUSDT` (spot) trong khi watchlist là `ETHUSDT.P` (futures) → giá khác nhau |

### 1.3. Chiến lược thực tế của bot
**Pin Bar reversal tại biên Bollinger Band** (mean-reversion), khung 1m:
- Vào LONG khi nến "rút chân" (râu dưới ≥50% thân) chạm dải dưới Bollinger; SHORT thì ngược lại tại dải trên.
- Lọc theo độ dốc đường Bollinger giữa (slope).
- SL ngay ngoài râu nến, TP = rủi ro × 2 (R:R 1:2).
- Đòn bẩy 200x, rủi ro 10% balance/lệnh.

---

## 2. Bản refactor (v2.0) — đã sửa

Đã dựng lại thành project sạch, tách lớp rõ ràng. **Bỏ hoàn toàn AI/Gemini.**

| File | Vai trò |
|---|---|
| `config.py` | Toàn bộ tham số chiến lược/risk/hệ thống (bỏ config Gemini) |
| `strategy.py` | **Logic thuần** (indicators, pinbar, signal) — dùng chung cho live & backtest |
| `scanner.py` | I/O Binance (đổi tên `BinanceScanner`, có retry), gọi `strategy` |
| `trading.py` | Paper trading engine: sizing, PnL có phí, circuit breaker, **lưu state JSON** |
| `telegram_bot.py` | Gửi tín hiệu (bỏ AIInsight, làm sạch symbol) |
| `main.py` | Wiring, scheduler, command handler **có whitelist chat_id** |
| `models.py` | Dataclasses gọn (`TokenAnalysis`, `Position`) |
| `backtest.py`, `backtest_week.py`, `optimize.py`, `trend_follow.py` | Bộ công cụ backtest & quét tham số |
| `tests/` | Unit test cho `strategy.py` |

**Cải tiến chính đã áp dụng:**
- Chiến lược: thêm **lọc đa khung (15m/1h)**, lọc **RSI/ADX/Volume**, **SL theo MAX(râu pinbar, ATR)**.
- Risk: đòn bẩy đưa vào config (mặc định hạ từ 200x → 50x), chặn balance ≤ 0, **circuit breaker** (max thua liên tiếp + drawdown ngày), tính phí 2 chiều vào PnL.
- Vận hành: **lưu/khôi phục state** (`state.json`), `trade_history.csv`, retry Binance, đồng bộ chu kỳ quét.
- Bảo mật: kiểm tra `chat_id`, `.gitignore` che `.env`/state.
- Chất lượng: dọn field thừa, magic number về config, gom state vào class, thêm pytest + backtest.

> Lưu ý kỹ thuật: `pandas-ta` yêu cầu `numpy < 2.0` (vì import `from numpy import NaN`). Đã pin trong `requirements.txt`.
> Các script backtest (`backtest_week.py`, `optimize.py`, `trend_follow.py`) tự tính chỉ báo bằng pandas thuần nên **không cần `pandas-ta`** — chạy được ngay với `requests + pandas + numpy`.

---

## 3. Kết quả backtest (bằng chứng cốt lõi)

Tất cả backtest mô phỏng nến-theo-nến (không nhìn tương lai), tính cả phí, và đã kiểm tra
dưới CẢ giả định bi quan (chạm SL trước) lẫn lạc quan (chạm TP trước) — hai giả định cho
kết quả gần như giống hệt, nên con số dưới đây là **robust**, không phải do mô hình thực thi.

### 3.1. Chiến lược Pin Bar reversal (mean-reversion)

| Khung | Giai đoạn | Tổ hợp có lãi | Tốt nhất | Win rate | Profit factor |
|---|---|---|---|---|---|
| 1m | 7 ngày (50x, risk 10%) | — | **‑72.6%** | 41% | 0.74 |
| 1m | 30 ngày | 0/48 | ‑9.8% | 23.5% | 0.32 |
| 3m | 30 ngày | 4/48 | **+7.7%** ⚠️ | 33.3% | 1.19 |
| 3m | **90 ngày** | **0/48** | **‑1.7%** | 30.0% | 0.82 |

⚠️ **Bài học quan trọng nhất:** cấu hình cho +7.7% ở 30 ngày (loose/RR3/x5/3%) khi test 90 ngày
thì **rớt khỏi top và chuyển sang âm**. Nếu chỉ nhìn 1 tháng gần nhất rồi chạy tiền thật → cháy.
Đây là minh hoạ kinh điển của **overfitting** và lý do phải validate trên mẫu dài + out-of-sample.

### 3.2. Chiến lược Trend-following (breakout Donchian + EMA + ADX, trailing stop ATR)

| Khung | Giai đoạn | Tổ hợp có lãi | Tốt nhất | Win rate | Profit factor |
|---|---|---|---|---|---|
| 3m | 90 ngày | 0/32 | ‑55.9% | 33.5% | 0.74 |
| 15m | 90 ngày | 0/32 | **‑8.0%** | 37.0% | 0.89 |
| 1h | 90 ngày | 0/32 | ‑8.9% | 25.0% | 0.56 |

Cái gần hòa nhất (trend-following 15m, PF 0.89) **vẫn lỗ sau phí**.

---

## 4. Vì sao không có lợi thế?

1. **Phí ăn mòn:** 0.04% × 2 chiều = 0.08%/vòng lệnh; nhân với hàng trăm lệnh là gánh nặng lớn khi edge ≈ 0.
2. **Khung ngắn quá nhiễu:** SL hẹp trên 1m/3m bị quét stop liên tục; breakout bị phá vỡ giả (whipsaw).
3. **Đòn bẩy không tạo edge:** ở risk 1%, mọi mức 5x/10x/20x/50x đều ra ~PF 1.0 — đòn bẩy chỉ **khuếch đại** kết quả (kể cả khi âm), không cải thiện bản chất tín hiệu. 50x chỉ làm cháy nhanh hơn.
4. **Chỉ báo TA đơn giản gần như không dự đoán được giá** ở các khung này — thị trường xấp xỉ "đồng xu trừ phí".
5. Giai đoạn 03→06/2026 có vẻ đi ngang/giật → bất lợi cho cả reversal lẫn breakout.

---

## 5. Khuyến nghị

**Không chạy tiền thật chiến lược hiện tại ở bất kỳ cấu hình nào.**

> Cảnh báo về việc "thử thêm chiến lược": nếu cứ thử đủ nhiều biến thể, **chắc chắn sẽ có một cái trông đẹp do ngẫu nhiên** (multiple-testing / p-hacking). Cái +7.7% rồi sập là ví dụ sống. Đừng để con số đẹp một giai đoạn đánh lừa.

Hướng đi thực tế:
1. **Dùng bot như công cụ học / cảnh báo** (paper trading hoặc chỉ báo điều kiện kỹ thuật), không kỳ vọng "thắng thị trường".
2. **Nếu thực sự muốn tìm edge:** đi xa hơn giá đơn thuần — funding rate, order-book, dữ liệu on-chain; khung lớn (4h/1d) với mục tiêu nắm giữ dài; và **bắt buộc** test trên **nhiều năm + out-of-sample + walk-forward**, không phải vài tháng.
3. **Tránh scalping đòn bẩy cao** — cách chắc chắn nhất để mất tiền.

---

## 6. Cách chạy lại (kiểm chứng độc lập)

```bash
pip install -r requirements.txt          # bot live cần pandas-ta (numpy<2.0)
# Cac script backtest chi can: pip install requests pandas numpy

python backtest_week.py --days 7                 # backtest 1 tuan (khung 1m)
python optimize.py --days 30 --interval 3m       # quet tham so pinbar, 30 ngay, 3m
python optimize.py --days 90 --interval 3m       # ... 90 ngay (kiem chung)
python trend_follow.py --days 90 --interval 15m  # quet tham so trend-following

pytest -q                                        # unit test logic chien luoc
python main.py --backtest                        # backtest qua entry chinh
python main.py                                   # chay live (paper trading + Telegram)
```

---

*Lưu ý chung: Đây không phải lời khuyên tài chính. Mọi kết quả backtest đều dựa trên dữ liệu quá khứ
và KHÔNG đảm bảo lợi nhuận tương lai. Crypto + đòn bẩy có rủi ro mất toàn bộ vốn. DYOR.*
