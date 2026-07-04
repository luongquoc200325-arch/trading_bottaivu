# Hướng dẫn cho AI: Tự động setup /claurspoly trên máy mới

Đây là file hướng dẫn dành cho AI đọc và thực thi. Không phải hướng dẫn cho người dùng.

Khi người dùng bảo mày đọc file này, nghĩa là: **mày cần tự làm toàn bộ các bước bên dưới bằng tool**, không hỏi lại, không chờ xác nhận từng bước. Làm xong báo cáo một lần.

---

## Bối cảnh

File này nằm trong folder `CLAUPOLY/`. Folder đó chứa toàn bộ components để chạy lệnh `/claurspoly` — một Polymarket research pipeline. Nhiệm vụ của mày là cài đúng chỗ để lệnh `/claurspoly` hoạt động trong Claude Code trên máy này.

---

## Bước 1 — Xác định CLAUPOLY_DIR

`CLAUPOLY_DIR` = folder chứa file AI_SETUP_GUIDE.md này. Dùng tool để tìm path tuyệt đối của nó.

---

## Bước 2 — Xác định PROJECT_DIR

`PROJECT_DIR` = nơi người dùng muốn đặt project (working directory mà họ sẽ `cd` vào khi dùng Claude Code).

Hỏi người dùng một câu duy nhất:
> "Bạn muốn đặt project folder ở đâu? (nhấn Enter để dùng Desktop\\clausdre)"

Nếu họ không nhập gì → dùng `$env:USERPROFILE\Desktop\clausdre`.

---

## Bước 3 — Tìm Python

Dùng PowerShell để tìm Python theo thứ tự ưu tiên:

```powershell
Get-Command python -ErrorAction SilentlyContinue
Get-Command python3 -ErrorAction SilentlyContinue
```

Nếu không tìm thấy, thử các path phổ biến:
- `$env:LOCALAPPDATA\Programs\Python\Python312\python.exe`
- `$env:LOCALAPPDATA\Programs\Python\Python311\python.exe`
- `$env:LOCALAPPDATA\Programs\Python\Python310\python.exe`
- `C:\Python312\python.exe`

Nếu vẫn không tìm thấy → báo người dùng cài Python rồi chạy lại. Dừng ở đây.

Lưu path tìm được vào biến `PYTHON_EXE`.

---

## Bước 4 — Cài Python packages

```powershell
& PYTHON_EXE -m pip install httpx openpyxl --quiet
```

---

## Bước 5 — Tạo folder structure trong PROJECT_DIR

Tạo các thư mục sau (tạo luôn nếu chưa có):
```
PROJECT_DIR\claukeodata\
PROJECT_DIR\.agent\agents\
PROJECT_DIR\.claude\commands\
```

---

## Bước 6 — Copy Python scripts

Copy 5 file từ `CLAUPOLY_DIR\claukeodata\` vào `PROJECT_DIR\claukeodata\`:
- `fetch_data.py`
- `create_excel.py`
- `polymarket_client.py`
- `market_scanner.py`
- `news_scanner.py`

---

## Bước 7 — Copy analysis framework

Copy `CLAUPOLY_DIR\claudepolyagent.md` → `PROJECT_DIR\.agent\agents\claudepolyagent.md`

---

## Bước 8 — Tạo file skill command (quan trọng: phải patch path)

Tạo file `PROJECT_DIR\.claude\commands\claurspoly.md` với nội dung sau.
Thay `PYTHON_EXE` và `PROJECT_DIR` bằng giá trị thực.

```
Chạy toàn bộ Polymarket research pipeline: kéo data mới → phân tích kèo.

## Bước 1 — Kéo data mới

Chạy script kéo data. Luôn kéo mới, không dùng data cũ:

```
PYTHON_EXE PROJECT_DIR\claukeodata\fetch_data.py
```

Chờ script chạy xong. Nếu lỗi thì báo cụ thể lỗi gì, đừng tiếp tục phân tích.

## Bước 2 — Đọc data và phân tích

Sau khi script chạy xong:
1. Đọc file `PROJECT_DIR\claukeodata\raw_poly_data.json` vừa tạo ra
2. Đọc kim chỉ nam phân tích tại `PROJECT_DIR\.agent\agents\claudepolyagent.md`
3. Phân tích và trả ra kèo theo đúng tinh thần trong claudepolyagent.md
```

---

## Bước 9 — Copy memory files

Memory files chứa accumulated lessons và feedback rules — thiếu thì AI mất context quan trọng.

Tính `MEMORY_DEST` theo công thức:
1. Lấy `PROJECT_DIR`
2. Thay tất cả `\` bằng `-`, thay `:` bằng `-`
3. Ví dụ: `C:\Users\abc\Desktop\clausdre` → `C--Users-abc-Desktop-clausdre`
4. `MEMORY_DEST` = `$env:USERPROFILE\.claude\projects\{encoded}\memory\`

Tạo thư mục `MEMORY_DEST` rồi copy 4 file từ `CLAUPOLY_DIR\claude_memory\`:
- `MEMORY.md`
- `feedback_claurspoly_output.md`
- `feedback_claurspoly_selection.md`
- `feedback_claurspoly_meta.md`

---

## Bước 10 — Kiểm tra

Sau khi hoàn tất, kiểm tra bằng cách list các file đã tạo:
```
PROJECT_DIR\.claude\commands\claurspoly.md       ← phải tồn tại
PROJECT_DIR\.agent\agents\claudepolyagent.md     ← phải tồn tại
PROJECT_DIR\claukeodata\fetch_data.py            ← phải tồn tại
MEMORY_DEST\MEMORY.md                            ← phải tồn tại
```

---

## Báo cáo kết quả

Sau khi xong tất cả, báo người dùng:
1. `PROJECT_DIR` đã setup ở đâu
2. Python dùng path nào
3. Memory copy vào đâu
4. Cách dùng: mở Claude Code, `cd PROJECT_DIR`, gõ `/claurspoly`

Nếu có bước nào fail, báo rõ lỗi gì và ở bước nào.
