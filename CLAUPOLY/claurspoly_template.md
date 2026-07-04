Chạy toàn bộ Polymarket research pipeline: kéo data mới → phân tích kèo.

## Bước 1 — Kéo data mới

Chạy script kéo data. Luôn kéo mới, không dùng data cũ:

```bash
C:\Users\dangp\AppData\Local\Programs\Python\Python312\python.exe C:\Users\dangp\OneDrive\Desktop\clausdre\claukeodata\fetch_data.py
```

Chờ script chạy xong. Nếu lỗi thì báo cụ thể lỗi gì, đừng tiếp tục phân tích.

## Bước 2 — Đọc data và phân tích

Sau khi script chạy xong:
1. Đọc file `C:\Users\dangp\OneDrive\Desktop\clausdre\claukeodata\raw_poly_data.json` vừa tạo ra
2. Đọc kim chỉ nam phân tích tại `C:\Users\dangp\OneDrive\Desktop\clausdre\.agent\agents\claudepolyagent.md`
3. Phân tích và trả ra kèo theo đúng tinh thần trong claudepolyagent.md
