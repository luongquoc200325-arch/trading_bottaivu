Chạy toàn bộ Polymarket research pipeline: kéo data mới → phân tích kèo.

## Bước 1 — Kéo data mới

Chạy script kéo data. Luôn kéo mới, không dùng data cũ:

```
python "C:\Users\Spores 06\OneDrive\Desktop\anti\CLAUPOLY\1\claukeodata\fetch_data.py"
```

Chờ script chạy xong. Nếu lỗi thì báo cụ thể lỗi gì, đừng tiếp tục phân tích.

## Bước 2 — Đọc data và phân tích

Sau khi script chạy xong:
1. Đọc file `C:\Users\Spores 06\OneDrive\Desktop\anti\CLAUPOLY\1\claukeodata\raw_poly_data.json` vừa tạo ra
2. Đọc kim chỉ nam phân tích tại `C:\Users\Spores 06\OneDrive\Desktop\anti\CLAUPOLY\1\.agent\agents\claudepolyagent.md`
3. Phân tích và trả ra kèo theo đúng tinh thần trong claudepolyagent.md
