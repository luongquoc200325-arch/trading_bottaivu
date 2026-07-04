---
name: feedback-claurspoly-selection
description: "Feedback về logic chọn kèo trong /claurspoly — cluster dedup, 4 câu hỏi bắt buộc, verify data trực tiếp"
metadata: 
  node_type: memory
  type: feedback
  originSessionId: 326933cf-994e-4868-aa31-3f86c0ce577c
---

## Nguyên tắc 1: Một cluster event = một kèo duy nhất

Nếu nhiều market cùng underlying event khác threshold (vd: 40/60/80 ships Hormuz), chỉ chọn kèo có edge tốt nhất. Không output 2+ kèo cùng cluster.

**Why:** Làm loãng focus, không giảm được risk thực sự, user cần biết kèo TỐT NHẤT chứ không phải tất cả kèo có thể bet.

**How to apply:** Identify cluster → chọn 1 → đưa số còn lại vào `notable_rejections` với lý do "dedup."

---

## Nguyên tắc 2: 4 câu hỏi bắt buộc trước khi recommend

Phải trả lời đủ 4 câu này với data cụ thể trước khi đưa kèo vào output:
1. Thị trường có đang mispricing không?
2. Tôi giải thích được cụ thể WHY không?
3. Tôi đủ tự tin recommend không?
4. User có thật sự make money được không?

**Why:** Session 2026-06-25: recommend BUY NO kèo 40 ships Hormuz dù không verify Portwatch data thực tế — thị trường pricing YES 80.5% là ĐÚNG (Portwatch ngày 20/6 = 35 tàu, chỉ cần thêm 5).

**How to apply:** Không được skip bất kỳ câu nào. Không qua được → không recommend, dù narrative nghe hợp lý.

---

## Nguyên tắc 3: P_est phải reflect tổng trọng bằng chứng — không phải độ thuyết phục của narrative

Lỗi tư duy điển hình (không chỉ Portwatch): xây được narrative hợp lý → tự động gắn P_est cao mà không kiểm tra narrative đó justify được bao nhiêu điểm xác suất thực sự.

**Why:** Narrative có thể đúng nhưng vẫn không đủ để push P_est gap lên 30-50 điểm. Thị trường cũng có lý do của họ. P_est phải reflect CẢ HAI PHÍA.

**How to apply:** Trước khi set P_est, bắt buộc viết ra: "Lập luận mạnh nhất của phía đối lập (phía thị trường) là gì?" → sau đó calibrate P_est sau khi đã tính cả hai phía, không phải chỉ phía mình.

Metric tự kiểm tra: nếu P_est cách P_market hơn 30 điểm, phải giải thích được tại sao evidence của mình outweigh evidence của market một cách cụ thể. Không làm được → hạ P_est gap xuống. Áp dụng cho mọi loại market, không riêng Portwatch.
