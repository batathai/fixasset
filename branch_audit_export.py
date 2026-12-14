"""
branch_audit_export.py — Export Excel "รายงานผลตรวจนับรายสาขา" แบบ Bata Thailand (2 ชีต)

  ชีต 1 "สรุปสาขา"        : Dashboard สรุป — รับตาม Master กี่รายการ / นับแล้ว / ยังไม่ได้นับ /
                             เพิ่มนอก Master / ไม่มี QR / ระบุจำนวนหลายชิ้น + แยกตามหมวด + รายการที่ต้องติดตาม
  ชีต 2 "รายละเอียดการนับ" : ทุกแถวของสาขา (Master + รายการเพิ่ม + ไม่มี QR) พร้อมสถานะ/วิธีนับ

วิธีต่อเข้า main.py (วางต่อท้ายไฟล์ ถัดจาก wh_import.register):
    import branch_audit_export
    branch_audit_export.register(app, get_current_user)

หลักการ:
- ไม่แตะฐานข้อมูล — frontend (dashboard.html) ส่งข้อมูลที่โหลดไว้แล้วมา backend คำนวณสรุปและจัดหน้าด้วย openpyxl
- hq_admin เท่านั้น
- สถานะแถว Master (rows[].status): pending / verified / unmatched(Serial ไม่ตรง) / damaged / อื่นๆ(ถือเป็น "ไม่พบ")
- แถวที่ auto=true คือแถวที่ถูกตัด (verify) อัตโนมัติจากรายการที่ระบุจำนวนหลายชิ้น (นับเป็น 1 ชิ้น/แถว)
"""
import io
import logging
import re
from datetime import datetime
from typing import Any, Dict, List, Optional

from fastapi import Depends, HTTPException
from fastapi.responses import StreamingResponse
from openpyxl import Workbook
from openpyxl.formatting.rule import DataBarRule
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from pydantic import BaseModel

# ── Bata brand palette ──────────────────────────────────────────
RED = "C8102E"
RED_DARK = "AB0D27"
INK = "222222"
GRAY_TXT = "777777"
GRAY_BG = "F5F5F7"
LINE = "D0D0D5"
GREEN = "1E7B34"
GREEN_BG = "E6F4EA"
AMBER = "B26A00"
AMBER_BG = "FFF4E0"
RED_BG = "FDECEE"
BLUE = "0F6AA8"
BLUE_BG = "E8F2FA"
FONT = "Tahoma"

NCOL = 12  # ชีตสรุปใช้ 12 คอลัมน์เท่าๆ กัน (การ์ด 4 ใบ × 3 คอลัมน์)

STATUS_TH = {
    "verified": "ตรวจพบ",
    "pending": "ยังไม่ได้นับ",
    "unmatched": "Serial ไม่ตรง",
    "damaged": "ชำรุด",
    "missing": "ไม่พบ",
}


class BranchAuditExportRequest(BaseModel):
    branch_label: str
    round_label: Optional[str] = ""
    session_status: Optional[str] = ""      # done / on_process / open / ""
    filename: Optional[str] = "store-audit.xlsx"
    rows: List[Dict[str, Any]]              # แถว Master ทั้งสาขา
    extras: List[Dict[str, Any]] = []       # เพิ่มนอก Master / ไม่มี QR (kind = extra | noqr)


def _thin():
    s = Side(style="thin", color=LINE)
    return Border(left=s, right=s, top=s, bottom=s)


def _f(size=10, bold=False, color=INK, italic=False):
    return Font(name=FONT, size=size, bold=bold, color=color, italic=italic)


def _fill(hex_):
    return PatternFill("solid", fgColor=hex_)


def _num(v, default=0):
    try:
        if v is None or v == "":
            return default
        return int(float(v))
    except (TypeError, ValueError):
        return default


def _seq_of(code: str) -> str:
    i = (code or "").upper().rfind("SEQ")
    return code[i:] if i >= 0 else ""


def _base_of(code: str) -> str:
    i = (code or "").upper().rfind("SEQ")
    return code[:i] if i >= 0 else (code or "")


def _method_of(r: Dict[str, Any]) -> str:
    if r.get("auto"):
        return "ตัดอัตโนมัติ"
    if r.get("status") == "pending":
        return "—"
    return "สแกนตรง"


def _compare_with_master(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """ทุกรหัสสินทรัพย์: diff < 0 = ยังไม่พบ, 0 = ครบ, > 0 = เกินทะเบียน"""
    groups: Dict[str, List[Dict[str, Any]]] = {}
    for r in rows:
        groups.setdefault(_base_of(str(r.get("code") or "")), []).append(r)

    result = []
    for base, items in sorted(groups.items()):
        direct = [r for r in items if r.get("status") != "pending" and not r.get("auto")]
        master = sum(max(_num(r.get("qty"), 1), 1) for r in items)
        counted = sum(max(_num(r.get("counted"), 1), 1) for r in direct)
        result.append({"code": base, "name": items[0].get("name"), "master": master,
                       "counted": counted, "diff": counted - master})
    return result


def _compute(req: BranchAuditExportRequest):
    rows = req.rows
    extras = [e for e in req.extras if e.get("kind") == "extra"]
    noqr = [e for e in req.extras if e.get("kind") == "noqr"]

    pending = [r for r in rows if r.get("status") == "pending"]
    counted = [r for r in rows if r.get("status") != "pending"]
    serial_bad = [r for r in rows if r.get("status") == "unmatched"]
    damaged = [r for r in rows if r.get("status") == "damaged"]
    direct = [r for r in counted if not r.get("auto")]
    auto = [r for r in counted if r.get("auto")]
    # จำนวนชิ้นจริง = ผลรวม Counted ของแถวที่สแกนตรง (แถวแม่ = จำนวนที่ระบุ รวมแถวลูกที่ตัดอัตโนมัติแล้ว — ห้ามนับซ้ำ)
    pieces = sum(max(_num(r.get("counted"), 1), 1) for r in direct)

    # ทุกรหัสสินทรัพย์ (ไม่รวม SEQ): จำนวนตามทะเบียนเทียบกับจำนวนที่นับได้
    compare = _compare_with_master(rows)

    # แยกตามหมวด (prefix 3 ตัวอักษรของ Asset Code)
    cats: Dict[str, Dict[str, Any]] = {}
    for r in rows:
        code = str(r.get("code") or "")
        key = code[:3].upper() or "—"
        c = cats.setdefault(key, {"name": r.get("name") or "", "master": 0, "counted": 0, "pending": 0, "pieces": 0})
        c["master"] += 1
        if r.get("status") == "pending":
            c["pending"] += 1
        else:
            c["counted"] += 1
            if not r.get("auto"):
                c["pieces"] += max(_num(r.get("counted"), 1), 1)

    # รายการค้างนับ จัดกลุ่มตาม Asset Code (ไม่รวม SEQ)
    grp: Dict[str, Dict[str, Any]] = {}
    for r in pending:
        b = _base_of(str(r.get("code") or ""))
        g = grp.setdefault(b, {"name": r.get("name") or "", "seqs": []})
        g["seqs"].append(_seq_of(str(r.get("code") or "")))

    return {
        "total": len(rows), "pending": pending, "counted": counted, "serial_bad": serial_bad,
        "damaged": damaged, "direct": direct, "auto": auto, "pieces": pieces, "compare": compare,
        "cats": cats, "pending_groups": grp, "extras": extras, "noqr": noqr,
    }


# ── helpers สำหรับชีตสรุป ────────────────────────────────────────
class _Sheet:
    def __init__(self, ws, ncol):
        self.ws, self.ncol, self.r = ws, ncol, 1

    def put(self, row, c1, c2, value, font=None, fill=None, align="left", valign="center", border=False, fmt=None, wrap=False):
        ws = self.ws
        if c2 > c1:
            ws.merge_cells(start_row=row, start_column=c1, end_row=row, end_column=c2)
        cell = ws.cell(row=row, column=c1, value=value)
        cell.font = font or _f()
        cell.alignment = Alignment(horizontal=align, vertical=valign, wrap_text=wrap)
        if fmt:
            cell.number_format = fmt
        for c in range(c1, c2 + 1):
            x = ws.cell(row=row, column=c)
            if fill:
                x.fill = fill
            if border:
                x.border = _thin()
        return cell


def _letterhead(sh: _Sheet, title: str, ncol: int):
    ws = sh.ws
    ws.row_dimensions[1].height = 30
    sh.put(1, 1, 2, "BATA", font=Font(name=FONT, size=22, bold=True, color=RED_DARK))
    sh.put(1, 3, 5, "THAILAND", font=Font(name=FONT, size=11, bold=True, color="444444"), valign="bottom")
    ws.row_dimensions[2].height = 20
    sh.put(2, 1, ncol, title, font=_f(12, True, "333333"))
    ws.row_dimensions[3].height = 4
    for c in range(1, ncol + 1):
        ws.cell(row=3, column=c).fill = _fill(RED)


def _section(sh: _Sheet, row: int, text: str, sub: str = ""):
    ws = sh.ws
    ws.row_dimensions[row].height = 22
    sh.put(row, 1, sh.ncol, text + (("   " + sub) if sub else ""), font=_f(11, True, RED_DARK), valign="bottom")
    for c in range(1, sh.ncol + 1):
        ws.cell(row=row, column=c).border = Border(bottom=Side(style="medium", color=RED))
    return row + 1


def _card(sh: _Sheet, row: int, c1: int, label: str, value, caption: str, color: str):
    ws = sh.ws
    c2 = c1 + 2
    fill = _fill(GRAY_BG)
    sh.put(row, c1, c2, label, font=_f(9, True, GRAY_TXT), fill=fill, align="center")
    sh.put(row + 1, c1, c2, value, font=Font(name=FONT, size=24, bold=True, color=color), fill=fill, align="center", fmt="#,##0")
    sh.put(row + 2, c1, c2, caption, font=_f(9, False, GRAY_TXT), fill=fill, align="center")
    # กรอบนอกของการ์ด
    thin = Side(style="thin", color=LINE)
    top = Side(style="medium", color=color)
    for rr in range(row, row + 3):
        for cc in range(c1, c2 + 1):
            ws.cell(row=rr, column=cc).border = Border(
                left=thin if cc == c1 else None, right=thin if cc == c2 else None,
                top=top if rr == row else None, bottom=thin if rr == row + 2 else None)


def _table_head(sh: _Sheet, row: int, cols):
    """cols = [(c1, c2, text, align), ...]"""
    sh.ws.row_dimensions[row].height = 20
    for c1, c2, text, align in cols:
        sh.put(row, c1, c2, text, font=_f(9, True, "FFFFFF"), fill=_fill(RED), align=align, border=True)


def _empty_note(sh: _Sheet, row: int, text="— ไม่มีรายการ —"):
    sh.put(row, 1, sh.ncol, text, font=_f(10, False, GRAY_TXT, True), align="center", border=True)
    return row + 1


def _build_summary(wb, req: BranchAuditExportRequest, d, exported_by: str):
    ws = wb.active
    ws.title = "สรุปสาขา"
    ws.sheet_view.showGridLines = False
    for c in range(1, NCOL + 1):
        ws.column_dimensions[get_column_letter(c)].width = 11.5
    sh = _Sheet(ws, NCOL)
    _letterhead(sh, "Fixed Asset Audit — สรุปผลการตรวจนับรายสาขา (Branch Summary)", NCOL)

    status_txt = {"done": "ปิดงานตรวจนับแล้ว", "on_process": "กำลังตรวจนับ", "open": "ยังไม่เริ่ม"}.get(req.session_status or "", "—")
    meta = [
        ("สาขา / Branch", req.branch_label),
        ("รอบตรวจ / Round", req.round_label or "—"),
        ("สถานะงาน / Status", status_txt),
        ("ออกรายงาน / Exported", datetime.now().strftime("%d/%m/%Y %H:%M") + "   โดย " + (exported_by or "—")),
    ]
    r = 4
    for k, v in meta:
        sh.put(r, 1, 3, k, font=_f(9, True, GRAY_TXT))
        sh.put(r, 4, NCOL, v, font=_f(10, True if k.startswith("สถานะ") else False,
                                      GREEN if (req.session_status == "done" and k.startswith("สถานะ")) else INK))
        r += 1

    total, n_pending, n_counted = d["total"], len(d["pending"]), len(d["counted"])
    pct = (n_counted / total) if total else 0

    r += 1
    r = _section(sh, r, "ภาพรวมการตรวจนับ", "OVERVIEW")
    r += 0
    # การ์ดแถวที่ 1
    _card(sh, r, 1, "รายการตาม MASTER", total, "รายการที่ต้องตรวจนับ", INK)
    _card(sh, r, 4, "นับแล้ว COUNTED", n_counted, f"{pct * 100:.1f}% ของ Master", GREEN)
    _card(sh, r, 7, "ยังไม่ได้นับ NOT COUNTED", n_pending, "รายการค้าง", RED if n_pending else GREEN)
    _card(sh, r, 10, "จำนวนชิ้นที่นับได้จริง", d["pieces"],
          f"สแกนตรง {len(d['direct'])} · ตัดอัตโนมัติ {len(d['auto'])} รายการ", BLUE)
    r += 3
    r += 1
    # การ์ดแถวที่ 2
    _card(sh, r, 1, "เพิ่มนอก MASTER EXTRA", len(d["extras"]), "สแกนแล้วไม่พบใน Master", AMBER if d["extras"] else GRAY_TXT)
    _card(sh, r, 4, "ไม่มี QR CODE NO TAG", len(d["noqr"]), "ขอให้ HQ ออกป้ายใหม่", AMBER if d["noqr"] else GRAY_TXT)
    _card(sh, r, 7, "SERIAL ไม่ตรง", len(d["serial_bad"]), "ต้องตรวจสอบ", RED if d["serial_bad"] else GRAY_TXT)
    _card(sh, r, 10, "ชำรุด DAMAGED", len(d["damaged"]), "รายการที่แจ้งชำรุด", RED if d["damaged"] else GRAY_TXT)
    r += 3
    r += 1

    # แถบความคืบหน้า
    ws.row_dimensions[r].height = 22
    sh.put(r, 1, 2, "ความคืบหน้า", font=_f(10, True, INK))
    # แถบความคืบหน้า: ใช้ Data Bar ของ Excel (ไม่ใช้ rich text — openpyxl 3.1.2 บน Railway เขียน CellRichText แล้ว error)
    bar = sh.put(r, 3, 10, pct, font=_f(10, True, RED_DARK), align="center", border=True, fmt="0.0%")
    ws.conditional_formatting.add(
        f"C{r}:J{r}",
        DataBarRule(start_type="num", start_value=0, end_type="num", end_value=1, color=RED, showValue=True))
    sh.put(r, 11, NCOL, f"({n_counted}/{total} รายการ)", font=_f(10, True, RED_DARK), align="right")
    r += 2

    # ── แยกตามหมวด ──
    r = _section(sh, r, "สรุปแยกตามหมวดสินทรัพย์", "BY CATEGORY (3 ตัวแรกของ Asset Code)")
    _table_head(sh, r, [(1, 2, "หมวด", "center"), (3, 6, "ตัวอย่างรายการ", "left"), (7, 7, "Master", "center"),
                        (8, 8, "นับแล้ว", "center"), (9, 9, "ค้างนับ", "center"), (10, 10, "ชิ้นที่นับ", "center"), (11, 12, "% สำเร็จ", "center")])
    r += 1
    for i, (k, v) in enumerate(sorted(d["cats"].items())):
        fill = _fill(GRAY_BG) if i % 2 else None
        p = (v["counted"] / v["master"]) if v["master"] else 0
        sh.put(r, 1, 2, k, font=_f(10, True), fill=fill, align="center", border=True)
        sh.put(r, 3, 6, v["name"], font=_f(10), fill=fill, border=True)
        sh.put(r, 7, 7, v["master"], fill=fill, align="center", border=True, fmt="#,##0")
        sh.put(r, 8, 8, v["counted"], font=_f(10, False, GREEN), fill=fill, align="center", border=True, fmt="#,##0")
        sh.put(r, 9, 9, v["pending"], font=_f(10, v["pending"] > 0, RED if v["pending"] else GRAY_TXT), fill=fill, align="center", border=True, fmt="#,##0")
        sh.put(r, 10, 10, v["pieces"], font=_f(10, False, BLUE), fill=fill, align="center", border=True, fmt="#,##0")
        sh.put(r, 11, 12, p, font=_f(10, True, GREEN if p >= 1 else (AMBER if p > 0 else RED)), fill=fill, align="center", border=True, fmt="0.0%")
        r += 1
    # แถวรวม
    sh.put(r, 1, 6, "รวมทั้งสาขา", font=_f(10, True), fill=_fill(RED_BG), align="right", border=True)
    sh.put(r, 7, 7, total, font=_f(10, True), fill=_fill(RED_BG), align="center", border=True, fmt="#,##0")
    sh.put(r, 8, 8, n_counted, font=_f(10, True, GREEN), fill=_fill(RED_BG), align="center", border=True, fmt="#,##0")
    sh.put(r, 9, 9, n_pending, font=_f(10, True, RED), fill=_fill(RED_BG), align="center", border=True, fmt="#,##0")
    sh.put(r, 10, 10, d["pieces"], font=_f(10, True, BLUE), fill=_fill(RED_BG), align="center", border=True, fmt="#,##0")
    sh.put(r, 11, 12, pct, font=_f(10, True, RED_DARK), fill=_fill(RED_BG), align="center", border=True, fmt="0.0%")
    r += 2

    # ── ยังไม่ได้นับ ──
    r = _section(sh, r, f"รายการที่ยังไม่ได้นับ ({n_pending} รายการ)", "NOT COUNTED — จัดกลุ่มตามรหัสสินทรัพย์")
    if d["pending_groups"]:
        _table_head(sh, r, [(1, 3, "Asset Code", "left"), (4, 8, "ชื่อสินทรัพย์", "left"), (9, 9, "ค้าง (รายการ)", "center"), (10, 12, "SEQ ที่ค้าง", "left")])
        r += 1
        for i, (b, g) in enumerate(sorted(d["pending_groups"].items())):
            fill = _fill(AMBER_BG) if i % 2 == 0 else None
            seqs = sorted(s for s in g["seqs"] if s)
            rng = (seqs[0] if len(seqs) == 1 else f"{seqs[0]} – {seqs[-1]}") if seqs else "—"
            sh.put(r, 1, 3, b, font=_f(10, True), fill=fill, border=True)
            sh.put(r, 4, 8, g["name"], fill=fill, border=True)
            sh.put(r, 9, 9, len(g["seqs"]), font=_f(10, True, RED), fill=fill, align="center", border=True)
            sh.put(r, 10, 12, rng, font=_f(9, False, GRAY_TXT), fill=fill, border=True)
            r += 1
    else:
        r = _empty_note(sh, r, "✓ ตรวจนับครบทุกรายการ")
    r += 1

    # ── ระบุจำนวนหลายชิ้น ──
    r = _section(sh, r, f"สรุปผลตรวจนับเทียบกับทะเบียน ({len(d['compare'])} รหัส)", "รวมตามรหัสสินทรัพย์ ครบทุกรายการ")
    sh.put(r, 1, NCOL, "ส่วนต่าง = นับได้ − จำนวนตามทะเบียน · ติดลบ = ยังไม่พบ · บวก = มีมากกว่าทะเบียน (ให้ HQ ตรวจสอบ)",
           font=_f(9, False, GRAY_TXT, True), wrap=True, valign="top")
    ws.row_dimensions[r].height = 26
    r += 1
    if d["compare"]:
        _table_head(sh, r, [(1, 3, "Asset Code", "left"), (4, 6, "ชื่อสินทรัพย์", "left"), (7, 7, "ตามทะเบียน", "center"),
                            (8, 8, "นับได้", "center"), (9, 9, "ส่วนต่าง", "center"), (10, 12, "ผลตรวจ", "left")])
        r += 1
        for i, m in enumerate(d["compare"]):
            fill = _fill(GRAY_BG) if i % 2 else None
            sh.put(r, 1, 3, m["code"], font=_f(10, True), fill=fill, border=True)
            sh.put(r, 4, 6, m["name"], fill=fill, border=True)
            sh.put(r, 7, 7, m["master"], fill=fill, align="center", border=True, fmt="#,##0")
            sh.put(r, 8, 8, m["counted"], font=_f(10, True, BLUE), fill=fill, align="center", border=True, fmt="#,##0")
            sh.put(r, 9, 9, m["diff"], font=_f(10, True), fill=fill, align="center", border=True, fmt="+#,##0;-#,##0;0")
            if m["diff"] < 0:
                sh.put(r, 10, 12, f"ไม่ครบ — ยังไม่พบ {-m['diff']} ชิ้น", font=_f(9, True, AMBER), fill=_fill(AMBER_BG), border=True)
            elif m["diff"] > 0:
                sh.put(r, 10, 12, f"เกินทะเบียน {m['diff']} ชิ้น", font=_f(9, True, RED), fill=_fill(RED_BG), border=True)
            else:
                sh.put(r, 10, 12, "ครบตามทะเบียน", font=_f(9, False, GREEN), fill=fill, border=True)
            r += 1
        short = -sum(m["diff"] for m in d["compare"] if m["diff"] < 0)
        over = sum(m["diff"] for m in d["compare"] if m["diff"] > 0)
        total_fill = _fill(RED_BG)
        sh.put(r, 1, 6, "รวมทั้งสาขา", font=_f(10, True), fill=total_fill, align="right", border=True)
        sh.put(r, 7, 7, sum(m["master"] for m in d["compare"]), font=_f(10, True), fill=total_fill, align="center", border=True, fmt="#,##0")
        sh.put(r, 8, 8, sum(m["counted"] for m in d["compare"]), font=_f(10, True, BLUE), fill=total_fill, align="center", border=True, fmt="#,##0")
        # ไม่หักกลบ ขาด/เกิน เป็นตัวเลขเดียว เพราะจะทำให้เข้าใจว่าขาดน้อยกว่าจริง
        sh.put(r, 9, 9, "", fill=total_fill, border=True)
        sh.put(r, 10, 12, f"ยังไม่พบ {short} ชิ้น · เกิน {over} ชิ้น", font=_f(9, True), fill=total_fill, border=True)
        r += 1
    else:
        r = _empty_note(sh, r)
    r += 1

    # ── เพิ่มนอก Master ──
    r = _section(sh, r, f"รายการที่เพิ่มนอก Master ({len(d['extras'])} รายการ)", "EXTRA — สแกนแล้วไม่พบใน Master")
    if d["extras"]:
        _table_head(sh, r, [(1, 3, "รหัสที่สแกน", "left"), (4, 7, "ชื่อ / คำอธิบาย", "left"), (8, 9, "Serial No.", "left"), (10, 12, "หมายเหตุ", "left")])
        r += 1
        for i, e in enumerate(d["extras"]):
            fill = _fill(AMBER_BG) if i % 2 == 0 else None
            sh.put(r, 1, 3, e.get("qr"), font=_f(10, True), fill=fill, border=True)
            sh.put(r, 4, 7, e.get("name"), fill=fill, border=True)
            sh.put(r, 8, 9, e.get("serial"), fill=fill, border=True)
            sh.put(r, 10, 12, e.get("remark"), font=_f(9, False, GRAY_TXT), fill=fill, border=True)
            r += 1
    else:
        r = _empty_note(sh, r)
    r += 1

    # ── ไม่มี QR ──
    r = _section(sh, r, f"ทรัพย์สินที่ไม่มี QR Code ({len(d['noqr'])} รายการ)", "NO TAG — ขอให้ HQ ออกป้ายใหม่")
    if d["noqr"]:
        _table_head(sh, r, [(1, 3, "อ้างอิง", "left"), (4, 7, "ชื่อ / คำอธิบาย", "left"), (8, 9, "Serial No.", "left"), (10, 12, "ตำแหน่ง / หมายเหตุ", "left")])
        r += 1
        for i, e in enumerate(d["noqr"]):
            fill = _fill(AMBER_BG) if i % 2 == 0 else None
            sh.put(r, 1, 3, e.get("qr"), font=_f(10, True), fill=fill, border=True)
            sh.put(r, 4, 7, e.get("name"), fill=fill, border=True)
            sh.put(r, 8, 9, e.get("serial"), fill=fill, border=True)
            sh.put(r, 10, 12, e.get("remark"), font=_f(9, False, GRAY_TXT), fill=fill, border=True, wrap=True)
            r += 1
    else:
        r = _empty_note(sh, r)
    r += 2

    # ── ลายเซ็น ──
    sh.put(r, 1, 5, "ผู้ตรวจนับ (Auditor)", font=_f(9, True))
    sh.put(r, 7, 12, "ผู้ตรวจสอบ / รับรอง (HQ)", font=_f(9, True))
    r += 3
    sh.put(r, 1, 5, "ลงชื่อ ................................ วันที่ ............", font=_f(9))
    sh.put(r, 7, 12, "ลงชื่อ ................................ วันที่ ............", font=_f(9))

    ws.page_setup.orientation = "portrait"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_options.horizontalCentered = True
    ws.oddFooter.center.text = "Bata Thailand · Fixed Asset Audit · หน้า &P / &N"


def _build_detail(wb, req: BranchAuditExportRequest, d, exported_by: str):
    ws = wb.create_sheet("รายละเอียดการนับ")
    ws.sheet_view.showGridLines = False
    widths = [6, 31, 44, 20, 24, 10, 11, 16, 15, 13]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ncol = len(widths)
    sh = _Sheet(ws, ncol)
    _letterhead(sh, "Fixed Asset Audit — รายละเอียดการตรวจนับทั้งหมด (Count Detail)", ncol)
    sh.put(4, 1, 2, "สาขา / Branch", font=_f(9, True, GRAY_TXT))
    sh.put(4, 3, ncol, req.branch_label, font=_f(10))
    sh.put(5, 1, 2, "รอบ / Round", font=_f(9, True, GRAY_TXT))
    sh.put(5, 3, ncol, (req.round_label or "—") + "      ออกรายงาน " + datetime.now().strftime("%d/%m/%Y %H:%M") + "  โดย " + (exported_by or "—"), font=_f(10))
    sh.put(6, 1, 2, "รวม / Total", font=_f(9, True, GRAY_TXT))
    sh.put(6, 3, ncol,
           f"Master {d['total']}  ·  นับแล้ว {len(d['counted'])}  ·  ค้างนับ {len(d['pending'])}  ·  เพิ่มนอก Master {len(d['extras'])}  ·  ไม่มี QR {len(d['noqr'])}",
           font=_f(10, True, RED_DARK))

    hr = 8
    heads = ["#", "Asset Code", "Asset Name", "Serial No.", "Location", "Master Qty", "Counted Qty", "Status", "Count Method", "Last Scan"]
    ws.row_dimensions[hr].height = 24
    for c, h in enumerate(heads, start=1):
        x = ws.cell(row=hr, column=c, value=h)
        x.font = _f(10, True, "FFFFFF")
        x.fill = _fill(RED)
        x.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        x.border = _thin()

    style_of = {
        "verified": (GREEN, GREEN_BG), "pending": (AMBER, AMBER_BG), "unmatched": (RED, RED_BG),
        "damaged": (RED, RED_BG), "extra": (BLUE, BLUE_BG), "noqr": (AMBER, AMBER_BG),
    }
    r = hr + 1
    n = 0

    def write(vals, status_key, status_text, method, zebra, auto=False):
        nonlocal r, n
        n += 1
        fg, bg = style_of.get(status_key, (INK, GRAY_BG))
        row_fill = _fill(GRAY_BG) if zebra else None
        for c, v in enumerate(vals, start=1):
            x = ws.cell(row=r, column=c, value=v)
            x.border = _thin()
            x.font = _f(10, c == 2)
            x.alignment = Alignment(horizontal="center" if c in (1, 6, 7, 9, 10) else "left", vertical="center", wrap_text=(c in (3, 5)))
            if row_fill:
                x.fill = row_fill
        st = ws.cell(row=r, column=8, value=status_text)
        st.font = _f(10, True, fg)
        st.fill = _fill(bg)
        st.alignment = Alignment(horizontal="center", vertical="center")
        st.border = _thin()
        m = ws.cell(row=r, column=9)
        m.font = _f(10, auto, BLUE if auto else GRAY_TXT)
        cq = ws.cell(row=r, column=7)
        if isinstance(cq.value, (int, float)) and cq.value > 1:
            cq.font = _f(10, True, BLUE)
        r += 1

    for i, x in enumerate(d_rows(req)):
        counted = x.get("counted")
        counted = _num(counted, 0) if counted not in (None, "") else None
        write([n + 1, x.get("code"), x.get("name"), x.get("serial") or "", x.get("location") or "",
               _num(x.get("qty"), 1), counted if counted is not None else "", None,
               _method_of(x), x.get("last_scan") or "-"],
              x.get("status") if x.get("status") in style_of else "verified",
              STATUS_TH.get(x.get("status"), str(x.get("status") or "—")),
              _method_of(x), i % 2 == 1, auto=bool(x.get("auto")))
    for i, e in enumerate(d["extras"]):
        write([n + 1, e.get("qr"), e.get("name"), e.get("serial") or "", "—", "—", "", None, "—", e.get("scanned_at") or "-"],
              "extra", "เพิ่มนอก Master", "—", i % 2 == 1)
    for i, e in enumerate(d["noqr"]):
        write([n + 1, e.get("qr"), e.get("name"), e.get("serial") or "", e.get("remark") or "", "—", "", None, "—", e.get("scanned_at") or "-"],
              "noqr", "ไม่มี QR", "—", i % 2 == 1)

    last = r - 1
    ws.freeze_panes = ws.cell(row=hr + 1, column=3)
    ws.auto_filter.ref = f"A{hr}:{get_column_letter(ncol)}{last}"
    ws.print_title_rows = f"{hr}:{hr}"
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth = 1
    ws.page_setup.fitToHeight = 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.oddFooter.center.text = "Bata Thailand · Fixed Asset Audit · หน้า &P / &N"


def d_rows(req: BranchAuditExportRequest):
    return req.rows


_ILLEGAL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def _clean(v):
    """ตัดอักขระควบคุมที่ Excel (openpyxl) ไม่ยอมรับ — Serial/ชื่อที่มาจากเครื่องสแกนอาจมีอักขระแปลกปน"""
    if isinstance(v, str):
        return _ILLEGAL.sub("", v)
    return v


def _clean_req(req: BranchAuditExportRequest) -> None:
    req.branch_label = _clean(req.branch_label)
    req.round_label = _clean(req.round_label)
    req.rows = [{k: _clean(v) for k, v in r.items()} for r in req.rows]
    req.extras = [{k: _clean(v) for k, v in e.items()} for e in req.extras]


def build_workbook(req: BranchAuditExportRequest, exported_by: str) -> io.BytesIO:
    _clean_req(req)
    d = _compute(req)
    wb = Workbook()
    _build_summary(wb, req, d, exported_by)
    _build_detail(wb, req, d, exported_by)
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def register(app, get_current_user):
    @app.post("/hq/export/branch-audit")
    def hq_export_branch_audit(req: BranchAuditExportRequest, user=Depends(get_current_user)):
        if user["role"] != "hq_admin":
            raise HTTPException(status_code=403, detail="HQ admin only")
        if not req.rows:
            raise HTTPException(status_code=400, detail="ไม่มีข้อมูลรายการของสาขา")
        try:
            buf = build_workbook(req, exported_by=user.get("employee_id") or user.get("full_name") or "—")
        except Exception as e:
            # คืนเป็น HTTPException (มี CORS header) แทน unhandled 500 — ไม่งั้นเบราว์เซอร์ขึ้นแค่ "Failed to fetch/CORS" ดูสาเหตุไม่ได้
            logging.exception("branch audit export failed")
            raise HTTPException(status_code=500, detail=f"สร้างไฟล์ไม่สำเร็จ: {type(e).__name__}: {e}")
        fname = (req.filename or "store-audit.xlsx").replace('"', "")
        return StreamingResponse(
            buf,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )
