# ============================================================
#  CLAUPOLY SETUP — chạy 1 lần trên máy mới
#  Yêu cầu: Python 3.x đã cài, Claude Code đã cài
# ============================================================
#  Cách chạy (PowerShell, mở bằng Run as Administrator không cần):
#    cd vào folder CLAUPOLY rồi:
#    .\SETUP.ps1
# ============================================================

$ErrorActionPreference = "Stop"

Write-Host ""
Write-Host "====== CLAUPOLY SETUP ======" -ForegroundColor Cyan

# ── 1. Tìm Python ────────────────────────────────────────────
Write-Host "`n[1] Tìm Python..." -ForegroundColor Yellow

$pyExe = $null
$candidates = @(
    (Get-Command python  -ErrorAction SilentlyContinue)?.Source,
    (Get-Command python3 -ErrorAction SilentlyContinue)?.Source,
    "$env:LOCALAPPDATA\Programs\Python\Python312\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python311\python.exe",
    "$env:LOCALAPPDATA\Programs\Python\Python310\python.exe",
    "C:\Python312\python.exe",
    "C:\Python311\python.exe"
)
foreach ($c in $candidates) {
    if ($c -and (Test-Path $c)) { $pyExe = $c; break }
}

if (-not $pyExe) {
    Write-Host "  [!] Không tìm thấy Python. Nhập path đầy đủ (vd: C:\Python312\python.exe):"
    $pyExe = Read-Host "  Python path"
    if (-not (Test-Path $pyExe)) { Write-Host "Path không tồn tại. Cài Python rồi chạy lại." -ForegroundColor Red; exit 1 }
}
Write-Host "  Python: $pyExe" -ForegroundColor Green

# ── 2. Hỏi project folder ────────────────────────────────────
Write-Host "`n[2] Project folder (nơi chứa clausdre hoặc tên khác)..." -ForegroundColor Yellow
Write-Host "  Nhấn Enter để dùng Desktop (mặc định), hoặc nhập path khác:"
$defaultProject = "$env:USERPROFILE\Desktop\clausdre"
$projectInput = Read-Host "  Project path [$defaultProject]"
$projectDir = if ($projectInput.Trim() -eq "") { $defaultProject } else { $projectInput.Trim() }

Write-Host "  Project folder: $projectDir" -ForegroundColor Green

# ── 3. Tạo thư mục ───────────────────────────────────────────
Write-Host "`n[3] Tạo thư mục..." -ForegroundColor Yellow
$scriptRoot = $PSScriptRoot

$dirs = @(
    "$projectDir\claukeodata",
    "$projectDir\.agent\agents",
    "$projectDir\.claude\commands"
)
foreach ($d in $dirs) {
    New-Item -ItemType Directory -Force $d | Out-Null
    Write-Host "  Created: $d"
}

# ── 4. Copy Python scripts ────────────────────────────────────
Write-Host "`n[4] Copy Python scripts..." -ForegroundColor Yellow
$pyFiles = @("fetch_data.py","create_excel.py","polymarket_client.py","market_scanner.py","news_scanner.py")
foreach ($f in $pyFiles) {
    Copy-Item "$scriptRoot\claukeodata\$f" "$projectDir\claukeodata\$f" -Force
    Write-Host "  Copied: $f"
}

# ── 5. Copy analysis framework ───────────────────────────────
Write-Host "`n[5] Copy claudepolyagent.md..." -ForegroundColor Yellow
Copy-Item "$scriptRoot\claudepolyagent.md" "$projectDir\.agent\agents\claudepolyagent.md" -Force
Write-Host "  Done"

# ── 6. Patch và copy skill command ───────────────────────────
Write-Host "`n[6] Tạo .claude\commands\claurspoly.md với path chính xác..." -ForegroundColor Yellow

$dataFile  = "$projectDir\claukeodata\raw_poly_data.json"
$fetchFile = "$projectDir\claukeodata\fetch_data.py"
$agentFile = "$projectDir\.agent\agents\claudepolyagent.md"

$cmdContent = @"
Chạy toàn bộ Polymarket research pipeline: kéo data mới → phân tích kèo.

## Bước 1 — Kéo data mới

Chạy script kéo data. Luôn kéo mới, không dùng data cũ:

``````
$pyExe $fetchFile
``````

Chờ script chạy xong. Nếu lỗi thì báo cụ thể lỗi gì, đừng tiếp tục phân tích.

## Bước 2 — Đọc data và phân tích

Sau khi script chạy xong:
1. Đọc file ``$dataFile`` vừa tạo ra
2. Đọc kim chỉ nam phân tích tại ``$agentFile``
3. Phân tích và trả ra kèo theo đúng tinh thần trong claudepolyagent.md
"@

$cmdContent | Out-File -FilePath "$projectDir\.claude\commands\claurspoly.md" -Encoding utf8
Write-Host "  Done"

# ── 7. Copy Claude memory ────────────────────────────────────
Write-Host "`n[7] Copy Claude memory..." -ForegroundColor Yellow

# Tính encoded project path (dấu \ và : → -)
$encodedPath = $projectDir -replace ":", "-" -replace "\\", "-"
$memDest = "$env:USERPROFILE\.claude\projects\$encodedPath\memory"
New-Item -ItemType Directory -Force $memDest | Out-Null

$memFiles = @("MEMORY.md","feedback_claurspoly_output.md","feedback_claurspoly_selection.md","feedback_claurspoly_meta.md")
foreach ($f in $memFiles) {
    Copy-Item "$scriptRoot\claude_memory\$f" "$memDest\$f" -Force
    Write-Host "  Copied memory: $f"
}

# ── 8. Cài Python packages ───────────────────────────────────
Write-Host "`n[8] Cài Python packages (httpx, openpyxl)..." -ForegroundColor Yellow
& $pyExe -m pip install httpx openpyxl --quiet
Write-Host "  Done" -ForegroundColor Green

# ── DONE ─────────────────────────────────────────────────────
Write-Host ""
Write-Host "====== SETUP HOÀN TẤT ======" -ForegroundColor Green
Write-Host ""
Write-Host "Mở Claude Code, cd vào: $projectDir"
Write-Host "Gõ /claurspoly là chạy được."
Write-Host ""
