import json
import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from datetime import datetime

# Filter thresholds (phải khớp với market_scanner.py)
MIN_VOLUME_USD    = 500_000.0
MIN_VOLUME_RELAX  = MIN_VOLUME_USD * 0.3   # 150_000
MIN_LIQUIDITY_USD = 10_000.0
MAX_DAYS          = 45
MIN_APR_PCT       = 20.0
PREFERRED_CATEGORIES = {"iran", "crypto", "cryptocurrency", "politics", "geopolitics", "pre-market"}
DIVERSITY_KEYWORDS   = ["fed", "spacex", "interest", "microstrategy", "bitcoin", "rates", "puffpaw", "opensea"]


def _build_reason(m: dict) -> str:
    parts = []

    # --- Rescued ---
    if m.get("rescued"):
        rr = m.get("rescue_reason", "keyword_crosslink")
        # extract just "N matches" portion if present
        import re
        match = re.search(r"\((\d+ matches)", rr)
        snippet = match.group(1) + ")" if match else rr
        return f"Keyword rescue ({snippet})"

    cat = m.get("category", "")
    vol     = m.get("volume_usd", 0)
    evt_vol = m.get("event_volume_usd", 0)
    eff_vol = max(vol, evt_vol)
    hrs     = m.get("hours_remaining", 0)
    title   = m.get("title", "").lower()

    # --- Category ---
    prefix = "★ " if cat in PREFERRED_CATEGORIES else ""
    parts.append(f"{prefix}{cat}")

    # --- Volume ---
    if eff_vol >= MIN_VOLUME_USD:
        if evt_vol > vol and evt_vol >= MIN_VOLUME_USD:
            parts.append("event vol >$500K")
        else:
            parts.append("vol >$500K")
    elif eff_vol >= MIN_VOLUME_RELAX:
        parts.append("vol >$150K (relaxed)")

    # --- Liquidity ---
    parts.append("liq >$10K")

    # --- Days / expiry rule ---
    days = hrs / 24
    if cat == "pre-market":
        parts.append(f"pre-market (days exempt, {days:.0f}d left)")
    elif any(k in title for k in DIVERSITY_KEYWORDS):
        parts.append(f"diversity kw ({days:.0f}d left)")
    else:
        parts.append(f"{days:.0f}d ≤{MAX_DAYS}d")

    return " | ".join(parts)


import os as _os
_HERE = _os.path.dirname(_os.path.abspath(__file__))

with open(_os.path.join(_HERE, "raw_poly_data.json"), "r", encoding="utf-8") as f:
    data = json.load(f)

ts = data["timestamp"]
dt = datetime.fromisoformat(ts.replace("+00:00", ""))
file_name = f"polymarket_{dt.strftime('%Y-%m-%d_%Hh%M')}_UTC.xlsx"
out_path = _os.path.join(_HERE, file_name)

wb = openpyxl.Workbook()
ws = wb.active
ws.title = "Markets"

# --- Styles ---
HEADER_FONT  = Font(name="Arial", bold=True, color="FFFFFF", size=10)
HEADER_FILL  = PatternFill("solid", start_color="1F4E79")
HEADER_ALIGN = Alignment(horizontal="center", vertical="center", wrap_text=True)

SUBCAT_FILLS = {
    "iran": PatternFill("solid", start_color="DAEEF3"),
}
DEFAULT_FILL = PatternFill("solid", start_color="FFFFFF")
RESCUED_FILL = PatternFill("solid", start_color="FCE4D6")

DATA_FONT      = Font(name="Arial", size=9)
DATA_ALIGN_C   = Alignment(horizontal="center", vertical="top")
DATA_ALIGN_L   = Alignment(vertical="top", wrap_text=True)
DATA_ALIGN_TOP = Alignment(vertical="top")

thin   = Side(style="thin", color="CCCCCC")
BORDER = Border(left=thin, right=thin, top=thin, bottom=thin)

COLS = [
    ("Market ID",       10),
    ("No",               5),
    ("Category",        12),
    ("Title",           45),
    ("YES Price",       10),
    ("NO Price",        10),
    ("Volume (USD)",    15),
    ("Event Vol (USD)", 15),
    ("Liquidity (USD)", 14),
    ("Hours Left",      10),
    ("End Date",        13),
    ("Rescued",          9),
    ("URL",             52),
    ("Lý do kéo về",    60),
]

# Meta header
ws.merge_cells(f"A1:{get_column_letter(len(COLS))}1")
meta = ws["A1"]
meta.value = (
    f"Polymarket Data Pull — {dt.strftime('%d/%m/%Y %H:%M')} UTC  |  "
    f"{len(data['markets'])} markets  |  "
    f"Filter: vol≥$500K, liq≥$10K, ≤{MAX_DAYS}d, whitelist categories"
)
meta.font = Font(name="Arial", bold=True, size=11, color="1F4E79")
meta.alignment = Alignment(horizontal="left", vertical="center")
ws.row_dimensions[1].height = 22

# Column headers
for ci, (col_name, col_w) in enumerate(COLS, start=1):
    c = ws.cell(row=2, column=ci, value=col_name)
    c.font = HEADER_FONT
    c.fill = HEADER_FILL
    c.alignment = HEADER_ALIGN
    c.border = BORDER
    ws.column_dimensions[get_column_letter(ci)].width = col_w
ws.row_dimensions[2].height = 30

# Data rows
for ri, mkt in enumerate(data["markets"], start=3):
    outcomes  = {o["name"].upper(): o["price"] for o in mkt.get("outcomes", [])}
    yes_price = outcomes.get("YES", "")
    no_price  = outcomes.get("NO", "")
    cat       = mkt.get("category", "other")
    rescued   = mkt.get("rescued", False)
    row_fill  = RESCUED_FILL if rescued else SUBCAT_FILLS.get(cat, DEFAULT_FILL)

    vals = [
        mkt.get("market_id", ""),
        ri - 2,                          # No (1-based row number)
        cat,
        mkt.get("title", "").strip(),
        yes_price,
        no_price,
        mkt.get("volume_usd", 0),
        mkt.get("event_volume_usd", 0),
        mkt.get("liquidity_usd", 0),
        mkt.get("hours_remaining", 0),
        mkt.get("end_date", "")[:10],
        "YES" if rescued else "",
        mkt.get("url", ""),
        _build_reason(mkt),
    ]

    for ci, val in enumerate(vals, start=1):
        c = ws.cell(row=ri, column=ci, value=val)
        c.font = DATA_FONT
        c.fill = row_fill
        c.border = BORDER
        # col 1=Market ID, 2=No, 3=Category, 4=Title, 5=YES, 6=NO,
        # 7=Vol, 8=EvtVol, 9=Liq, 10=Hrs, 11=End Date, 12=Rescued, 13=URL, 14=Reason
        if ci == 2:
            c.alignment = DATA_ALIGN_C
        elif ci in (5, 6):
            c.number_format = "0.0%"
            c.alignment = DATA_ALIGN_C
        elif ci in (7, 8, 9):
            c.number_format = "#,##0"
            c.alignment = DATA_ALIGN_C
        elif ci == 10:
            c.number_format = "#,##0.0"
            c.alignment = DATA_ALIGN_C
        elif ci in (11, 12):
            c.alignment = DATA_ALIGN_C
        elif ci in (13, 14):
            c.alignment = DATA_ALIGN_L
        else:
            c.alignment = DATA_ALIGN_TOP

    ws.row_dimensions[ri].height = 45

ws.freeze_panes = "A3"
ws.auto_filter.ref = f"A2:{get_column_letter(len(COLS))}{2 + len(data['markets'])}"

# ── Sheet 2: Filter Rules ─────────────────────────────────────────────────────
wf = wb.create_sheet("Filter Rules")

SEC_FONT  = Font(name="Arial", bold=True, color="FFFFFF", size=10)
SEC_FILL  = PatternFill("solid", start_color="1F4E79")
SEC_ALIGN = Alignment(horizontal="left", vertical="center")
KEY_FONT  = Font(name="Arial", bold=True, size=9)
VAL_FONT  = Font(name="Arial", size=9)
VAL_ALIGN = Alignment(vertical="top", wrap_text=True)
NOTE_FONT = Font(name="Arial", size=9, italic=True, color="595959")

wf.column_dimensions["A"].width = 28
wf.column_dimensions["B"].width = 70

def sec(row, title):
    c = wf.cell(row=row, column=1, value=title)
    c.font = SEC_FONT; c.fill = SEC_FILL; c.alignment = SEC_ALIGN
    wf.merge_cells(f"A{row}:B{row}")
    wf.row_dimensions[row].height = 18

def row(r, key, val, note=None):
    ck = wf.cell(row=r, column=1, value=key)
    ck.font = KEY_FONT; ck.alignment = VAL_ALIGN
    cv = wf.cell(row=r, column=2, value=val)
    cv.font = NOTE_FONT if note else VAL_FONT
    cv.alignment = VAL_ALIGN
    wf.row_dimensions[r].height = 30

r = 1

# Title
wf.merge_cells("A1:B1")
t = wf.cell(row=1, column=1, value="Polymarket Scanner — Filter Rules")
t.font = Font(name="Arial", bold=True, size=13, color="1F4E79")
t.alignment = Alignment(horizontal="left", vertical="center")
wf.row_dimensions[1].height = 26
r = 2

sec(r, "Threshold Filters (all must pass)"); r += 1
row(r, "Min Volume",    "≥ $500,000 USD  (dùng max của market volume và event volume)"); r += 1
row(r, "Min Liquidity", "≥ $10,000 USD"); r += 1
row(r, "Max Expiry",    "≤ 45 ngày còn lại"); r += 1
row(r, "Min APR",       "≥ 20%  (áp dụng cho outcome giá thấp 0.05–0.60)"); r += 1
row(r, "Edge",          "Ít nhất 1 outcome có giá trong khoảng 0.02–0.98  HOẶC  APR > 20%"); r += 1

r += 1
sec(r, "Category Filter"); r += 1
row(r, "Whitelist (pass)",
    "politics, crypto, cryptocurrency, iran, finance, geopolitics, tech, economy, pre-market, other, none"); r += 1
row(r, "Excluded (block)",
    "sports, esports, culture, weather, mentions, elections, entertainment, pop-culture, celebrity, music, movies, tv, awards, reality-tv, gaming"); r += 1
row(r, "Preferred (★)",
    "iran, crypto, cryptocurrency, politics, geopolitics, pre-market  → được đánh dấu ★ trong cột Lý do"); r += 1

r += 1
sec(r, "Keyword Filters"); r += 1
row(r, "Blacklist (block)",
    "messi, ronaldo, neymar, mbappé, haaland, lebron, curry, nba, nfl, nhl, mlb, epl, f1, oscar, grammy, emmy, ...  (sport/culture names)"); r += 1
row(r, "Diversity keywords (relax days→90d)",
    "fed, spacex, interest, microstrategy, bitcoin, rates, puffpaw, opensea"); r += 1

r += 1
sec(r, "Special Rules"); r += 1
row(r, "Volume relaxed",
    "Nếu < 20 markets pass primary filter → hạ ngưỡng volume xuống 30% ($150,000)"); r += 1
row(r, "Pre-market exempt",
    "Category = pre-market → bỏ qua giới hạn 45 ngày (thường có end_date xa > 1 năm)"); r += 1
row(r, "Keyword rescue",
    "Pre-market market bị loại do days → được kéo lại nếu keywords trùng với ≥ N market đã pass  (cột Rescued = YES, Lý do = 'Keyword rescue')"); r += 1
row(r, "Safe play",
    "is_safe_play = True khi: giá ≥ 0.90, còn ≤ 48 giờ, liquidity ≥ $5,000  → guaranteed near-expiry return"); r += 1

r += 1
sec(r, "Color Legend (sheet Markets)"); r += 1
row(r, "Xanh nước biển nhạt", "Category = iran"); r += 1
row(r, "Cam nhạt",            "Rescued market (keyword rescue)"); r += 1
row(r, "Trắng",               "Tất cả category còn lại"); r += 1

# ── Sheet 3: Kèo Picks ───────────────────────────────────────────────────────
keo_path = _os.path.join(_HERE, "keo_latest.json")
if _os.path.exists(keo_path):
    with open(keo_path, "r", encoding="utf-8") as fk:
        keo_data = json.load(fk)

    wk = wb.create_sheet("Kèo Picks")

    # Column layout
    KEO_COLS = [
        ("Rank",        5),
        ("Title",       52),
        ("BUY",          7),
        ("P_market",    10),
        ("P_est",        9),
        ("Edge Type",   28),
        ("APR %",        9),
        ("Kelly %",      9),
        ("Bet ($)",     11),
        ("Cluster",     18),
        ("Hrs Left",     9),
        ("Liq ($)",     14),
    ]
    for ci, (_, w) in enumerate(KEO_COLS, 1):
        wk.column_dimensions[get_column_letter(ci)].width = w

    # Styles
    TITLE_FONT   = Font(name="Arial", bold=True, size=13, color="1F4E79")
    META_FONT    = Font(name="Arial", size=9, italic=True, color="595959")
    SEC_H_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    SEC_H_FILL   = PatternFill("solid", start_color="1F4E79")
    SEC_H_ALIGN  = Alignment(horizontal="left", vertical="center")
    TBL_H_FONT   = Font(name="Arial", bold=True, color="FFFFFF", size=9)
    TBL_H_FILL   = PatternFill("solid", start_color="2E75B6")
    TBL_H_ALIGN  = Alignment(horizontal="center", vertical="center", wrap_text=True)
    YES_FILL     = PatternFill("solid", start_color="E2EFDA")
    NO_FILL      = PatternFill("solid", start_color="FCE4D6")
    SUB_H_FILL   = PatternFill("solid", start_color="D6E4F0")
    SUB_H_FONT   = Font(name="Arial", bold=True, size=9, color="1F4E79")
    WRAP_FONT    = Font(name="Arial", size=9)
    WRAP_ALIGN   = Alignment(vertical="top", wrap_text=True)
    C_ALIGN      = Alignment(horizontal="center", vertical="top")
    REJ_FILL     = PatternFill("solid", start_color="F2F2F2")
    LABEL_FONT   = Font(name="Arial", bold=True, size=9)
    thin_s       = Side(style="thin", color="CCCCCC")
    KEO_BORDER   = Border(left=thin_s, right=thin_s, top=thin_s, bottom=thin_s)

    keo_list     = keo_data.get("keo", [])
    session_dt   = datetime.fromisoformat(keo_data["session_timestamp"].replace("+00:00", ""))
    n_cols       = len(KEO_COLS)
    last_col_ltr = get_column_letter(n_cols)

    def kw_sec(ws_, r_, title_):
        ws_.merge_cells(f"A{r_}:{last_col_ltr}{r_}")
        c_ = ws_.cell(row=r_, column=1, value=title_)
        c_.font = SEC_H_FONT; c_.fill = SEC_H_FILL; c_.alignment = SEC_H_ALIGN
        ws_.row_dimensions[r_].height = 18

    # Row 1: title
    wk.merge_cells(f"A1:{last_col_ltr}1")
    t_ = wk.cell(row=1, column=1,
                 value=f"Kèo Picks — {session_dt.strftime('%d/%m/%Y %H:%M')} UTC")
    t_.font = TITLE_FONT
    t_.alignment = Alignment(horizontal="left", vertical="center")
    wk.row_dimensions[1].height = 26

    # Row 2: session meta
    wk.merge_cells(f"A2:{last_col_ltr}2")
    meta_val = (
        f"Bankroll: ${keo_data['bankroll']:,}  |  "
        f"Markets analyzed: {keo_data['total_markets_analyzed']}  |  "
        f"Kèo chọn: {keo_data['keo_count']}  |  "
        f"Total exposure: ${keo_data['total_exposure']:,} ({keo_data['exposure_pct']:.1f}% bankroll)"
    )
    m_ = wk.cell(row=2, column=1, value=meta_val)
    m_.font = META_FONT
    m_.alignment = Alignment(horizontal="left", vertical="center")
    wk.row_dimensions[2].height = 16

    # Row 3: empty
    wk.row_dimensions[3].height = 6

    # ─ Section: Kèo Table ─────────────────────────────────────────────────────
    r = 4
    kw_sec(wk, r, "Kèo được chọn"); r += 1

    # Table header
    for ci, (col_name, _) in enumerate(KEO_COLS, 1):
        c_ = wk.cell(row=r, column=ci, value=col_name)
        c_.font = TBL_H_FONT; c_.fill = TBL_H_FILL
        c_.alignment = TBL_H_ALIGN; c_.border = KEO_BORDER
    wk.row_dimensions[r].height = 28
    r += 1

    for keo in keo_list:
        row_fill = YES_FILL if keo["direction"] == "YES" else NO_FILL
        vals = [
            keo["rank"],
            keo["title"],
            f"BUY {keo['direction']}",
            keo["p_market"],
            keo["p_est"],
            keo["edge_type"],
            keo["apr"],
            keo["kelly_full_pct"],
            keo["bet_size"],
            keo.get("cluster") or "—",
            keo["hours_remaining"],
            keo["liquidity_usd"],
        ]
        for ci, val in enumerate(vals, 1):
            c_ = wk.cell(row=r, column=ci, value=val)
            c_.font = WRAP_FONT; c_.fill = row_fill; c_.border = KEO_BORDER
            if ci == 1:
                c_.alignment = C_ALIGN
            elif ci == 3:
                c_.alignment = C_ALIGN
                c_.font = Font(name="Arial", bold=True, size=9,
                               color="006100" if keo["direction"] == "YES" else "9C0006")
            elif ci in (4, 5):
                c_.number_format = "0.0%"; c_.alignment = C_ALIGN
            elif ci in (7, 8):
                c_.number_format = "0.0"; c_.alignment = C_ALIGN
            elif ci == 9:
                c_.number_format = "#,##0"; c_.alignment = C_ALIGN
            elif ci == 10:
                c_.alignment = C_ALIGN
            elif ci == 11:
                c_.number_format = "#,##0.0"; c_.alignment = C_ALIGN
            elif ci == 12:
                c_.number_format = "#,##0"; c_.alignment = C_ALIGN
            else:
                c_.alignment = WRAP_ALIGN
        wk.row_dimensions[r].height = 40
        r += 1

    # ─ Section: Per-kèo reasoning ─────────────────────────────────────────────
    r += 1
    kw_sec(wk, r, "Lý do chọn & Rủi ro từng kèo"); r += 1

    for keo in keo_list:
        # Sub-header for this kèo
        wk.merge_cells(f"A{r}:{last_col_ltr}{r}")
        sh = wk.cell(row=r, column=1,
                     value=f"#{keo['rank']} — BUY {keo['direction']}  |  {keo['title']}")
        sh.font = SUB_H_FONT; sh.fill = SUB_H_FILL
        sh.alignment = Alignment(horizontal="left", vertical="center")
        wk.row_dimensions[r].height = 18
        r += 1

        # Edge one-liner
        wk.merge_cells(f"A{r}:B{r}")
        wk.cell(row=r, column=1, value="Edge").font = LABEL_FONT
        wk.cell(row=r, column=1).alignment = WRAP_ALIGN
        wk.merge_cells(f"C{r}:{last_col_ltr}{r}")
        ev = wk.cell(row=r, column=3, value=keo["edge_one_line"])
        ev.font = Font(name="Arial", size=9, italic=True); ev.alignment = WRAP_ALIGN
        wk.row_dimensions[r].height = 30
        r += 1

        # Resolution
        wk.merge_cells(f"A{r}:B{r}")
        wk.cell(row=r, column=1, value="Resolution").font = LABEL_FONT
        wk.cell(row=r, column=1).alignment = WRAP_ALIGN
        wk.merge_cells(f"C{r}:{last_col_ltr}{r}")
        rv = wk.cell(row=r, column=3, value=keo["resolution"])
        rv.font = WRAP_FONT; rv.alignment = WRAP_ALIGN
        wk.row_dimensions[r].height = 35
        r += 1

        # Lý do bullets
        wk.merge_cells(f"A{r}:B{r}")
        wk.cell(row=r, column=1, value="Lý do").font = LABEL_FONT
        wk.cell(row=r, column=1).alignment = WRAP_ALIGN
        bullets = "\n".join(f"• {pt}" for pt in keo.get("ly_do", []))
        wk.merge_cells(f"C{r}:{last_col_ltr}{r}")
        bv = wk.cell(row=r, column=3, value=bullets)
        bv.font = WRAP_FONT; bv.alignment = WRAP_ALIGN
        # Estimate height: ~15pt per bullet
        wk.row_dimensions[r].height = max(60, len(keo.get("ly_do", [])) * 18)
        r += 1

        # Rủi ro bullets
        wk.merge_cells(f"A{r}:B{r}")
        wk.cell(row=r, column=1, value="Rủi ro").font = LABEL_FONT
        wk.cell(row=r, column=1).alignment = WRAP_ALIGN
        risks = "\n".join(f"• {pt}" for pt in keo.get("risks", []))
        wk.merge_cells(f"C{r}:{last_col_ltr}{r}")
        rk = wk.cell(row=r, column=3, value=risks)
        rk.font = Font(name="Arial", size=9, color="9C0006"); rk.alignment = WRAP_ALIGN
        wk.row_dimensions[r].height = max(40, len(keo.get("risks", [])) * 18)
        r += 1

        # Spacer
        wk.row_dimensions[r].height = 6
        r += 1

    # ─ Section: Notable Rejections ────────────────────────────────────────────
    r += 1
    kw_sec(wk, r, "Market được xem xét nhưng loại"); r += 1

    rej_list = keo_data.get("notable_rejections", [])
    if rej_list:
        # Rejection table header
        wk.cell(row=r, column=1, value="Market").font = TBL_H_FONT
        wk.cell(row=r, column=1).fill = TBL_H_FILL
        wk.cell(row=r, column=1).alignment = TBL_H_ALIGN
        wk.merge_cells(f"A{r}:C{r}")
        wk.cell(row=r, column=4, value="Lý do loại").font = TBL_H_FONT
        wk.cell(row=r, column=4).fill = TBL_H_FILL
        wk.cell(row=r, column=4).alignment = TBL_H_ALIGN
        wk.merge_cells(f"D{r}:{last_col_ltr}{r}")
        wk.row_dimensions[r].height = 20
        r += 1

        for rej in rej_list:
            c1 = wk.cell(row=r, column=1, value=rej.get("title", ""))
            c1.font = WRAP_FONT; c1.fill = REJ_FILL; c1.alignment = WRAP_ALIGN
            wk.merge_cells(f"A{r}:C{r}")
            c2 = wk.cell(row=r, column=4, value=rej.get("reason", ""))
            c2.font = WRAP_FONT; c2.fill = REJ_FILL; c2.alignment = WRAP_ALIGN
            wk.merge_cells(f"D{r}:{last_col_ltr}{r}")
            wk.row_dimensions[r].height = 45
            r += 1

    # ─ Section: Selection Framework ───────────────────────────────────────────
    r += 1
    kw_sec(wk, r, "Framework chọn kèo"); r += 1

    fw = keo_data.get("selection_framework", {})
    fw_rows = [
        ("Bước 1 — Lọc data",       fw.get("buoc1", "")),
        ("Bước 2 — Screening",       fw.get("buoc2", "")),
        ("Bước 3 — Edge identification", fw.get("buoc3", "")),
        ("Bước 4 — Selection rule",  fw.get("buoc4", "")),
        ("Bước 5 — Sizing (1/4 Kelly)", fw.get("buoc5", "")),
        ("Bước 6 — Cluster check",   fw.get("buoc6", "")),
    ]
    ec = fw.get("edge_categories", {})
    fw_rows += [
        ("Edge: Resolution mismatch", ec.get("resolution_mismatch", "")),
        ("Edge: Process reality",     ec.get("process_reality", "")),
        ("Edge: Professional lag",    ec.get("professional_lag", "")),
    ]

    for key, val in fw_rows:
        wk.merge_cells(f"A{r}:C{r}")
        ck = wk.cell(row=r, column=1, value=key)
        ck.font = LABEL_FONT; ck.alignment = WRAP_ALIGN
        wk.merge_cells(f"D{r}:{last_col_ltr}{r}")
        cv = wk.cell(row=r, column=4, value=val)
        cv.font = WRAP_FONT; cv.alignment = WRAP_ALIGN
        wk.row_dimensions[r].height = 35
        r += 1

    wk.freeze_panes = "A5"

wb.save(out_path)
print(f"Saved: {out_path}")
