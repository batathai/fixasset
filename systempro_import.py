"""นำเข้าไฟล์ Excel จาก System Pro (Asset ใหม่ และ Write-off)

หลักการ
- อ่านคอลัมน์ตาม "ชื่อหัวคอลัมน์" (ไม่ใช่ลำดับ) รองรับทั้งรายงานแบบจัดกลุ่มและตารางเรียบ
- แถวที่มี "เลขที่จำหน่าย" = write-off, ไม่มี = asset ใหม่
- คีย์คือ (รหัสสินทรัพย์, ลำดับ); qr_key = รหัส + 'SEQ' + ลำดับ (ตรงกับสติกเกอร์)
- ไม่เขียนทับข้อมูลของ asset ที่มีอยู่ และไม่ย้าย location
- ถ้าไฟล์มี Grand Total ต้องตรงกับผลรวมที่อ่านได้ ไม่งั้นไม่รับไฟล์
"""
import io
from datetime import datetime

import openpyxl
import psycopg2.extras
import xlrd


class ImportFileError(ValueError):
    pass


_STATUS = {"A": "active", "D": "disposed", "T": "transferred", "M": "missing"}


def _text(v):
    if v is None:
        return ""
    if isinstance(v, float) and v.is_integer():
        return str(int(v))
    return str(v).strip()


def _number(v):
    try:
        return float(str(v).replace(",", "")) if _text(v) != "" else 0.0
    except ValueError:
        raise ImportFileError(f"ค่าตัวเลขไม่ถูกต้อง: {v!r}")


def _date(v, datemode):
    if hasattr(v, "strftime"):
        return v.strftime("%Y-%m-%d")
    if isinstance(v, (int, float)) and datemode is not None:
        y, m, d = xlrd.xldate_as_tuple(v, datemode)[:3]
        return f"{y:04d}-{m:02d}-{d:02d}"
    s = _text(v)
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
        except ValueError:
            continue
        year = dt.year - 543 if dt.year > 2400 else dt.year
        return f"{year:04d}-{dt.month:02d}-{dt.day:02d}"
    return None


def _load_grid(content, filename):
    if not content:
        raise ImportFileError("ไฟล์ว่างเปล่า")
    name = (filename or "").lower()
    try:
        if name.endswith(".xls"):
            wb = xlrd.open_workbook(file_contents=content, logfile=io.StringIO())
            sh = wb.sheet_by_index(0)
            return [sh.row_values(i) for i in range(sh.nrows)], wb.datemode
        if name.endswith(".xlsx"):
            wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True, read_only=True)
            return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)], None
    except Exception as e:
        raise ImportFileError(f"เปิดไฟล์ไม่ได้: {e}")
    raise ImportFileError("รองรับเฉพาะไฟล์ .xls หรือ .xlsx")


def parse(content, filename):
    grid, datemode = _load_grid(content, filename)

    head = next((i for i, r in enumerate(grid[:15]) if any(_text(c) == "รหัสสินทรัพย์" for c in r)), None)
    if head is None:
        raise ImportFileError("ไม่พบหัวคอลัมน์ 'รหัสสินทรัพย์' — ไฟล์นี้ไม่ใช่รายงานจาก System Pro")
    cols = {}
    for r in grid[head:head + 2]:
        for i, c in enumerate(r):
            label = _text(c)
            if label and label not in cols:
                cols[label] = i
    missing = [x for x in ("ลำดับ", "รหัสที่ตั้ง", "จำนวน") if x not in cols]
    if missing:
        raise ImportFileError("ไฟล์ไม่มีคอลัมน์ " + ", ".join(f"'{m}'" for m in missing)
                              + (" — ให้ export จาก System Pro แบบมีคอลัมน์ลำดับ" if "ลำดับ" in missing else ""))

    def cell(row, label):
        i = cols.get(label)
        return row[i] if i is not None and i < len(row) else None

    rows, carry, grand = [], {}, None
    keep = {"code": "รหัสสินทรัพย์", "name_th": "รายละเอียดสินทรัพย์(ไทย)", "name_en": "รายละเอียดสินทรัพย์(อังกฤษ)",
            "dept": "รหัสหน่วยงาน/ฝ่าย", "loc": "รหัสที่ตั้ง", "locname": "ชื่อที่ตั้ง"}
    for n, row in enumerate(grid[head + 1:], start=head + 2):
        if row and _text(row[0]).lower() == "grand total":
            grand = (_number(cell(row, "จำนวน")), _number(cell(row, "มูลค่าสินทรัพย์")))
            continue
        seq = _text(cell(row, "ลำดับ"))
        date_raw = cell(row, "วันที่ซื้อ")
        if not seq or not _text(date_raw):
            continue  # หัวตารางย่อย / แถวรวมย่อย
        for key, label in keep.items():
            v = _text(cell(row, label))
            if v:
                carry[key] = v
        code = carry.get("code", "")
        if not code or "total" in code.lower():
            raise ImportFileError(f"แถว {n}: ไม่พบรหัสสินทรัพย์")
        if not carry.get("loc"):
            raise ImportFileError(f"แถว {n}: ไม่พบรหัสที่ตั้ง")
        status = _text(cell(row, "สถานะสินทรัพย์")).upper()
        rows.append({
            "row": n, "code": code, "seq": seq.zfill(3),
            "name": carry.get("name_en") or carry.get("name_th") or "",
            "dept": carry.get("dept") or None,
            "loc": carry["loc"], "locname": carry.get("locname", ""),
            "serial": _text(cell(row, "เลขที่เครื่อง")) or None,
            "status": _STATUS.get(status, "active"),
            "date": _date(date_raw, datemode),
            "qty": _number(cell(row, "จำนวน")),
            "value": _number(cell(row, "มูลค่าสินทรัพย์")),
            "dep": _number(cell(row, "คสส.")),
            "nbv": _number(cell(row, "มูลค่าทางบัญชี")),
            "doc": _text(cell(row, "เลขที่จำหน่าย")),
            "wo_date": _date(cell(row, "วันที่จำหน่าย"), datemode),
            "wo_code": _text(cell(row, "รหัสจำหน่าย")),
        })

    if not rows:
        raise ImportFileError("ไม่พบแถวข้อมูลในไฟล์")
    seen = set()
    for r in rows:
        key = (r["code"], r["seq"])
        if key in seen:
            raise ImportFileError(f"แถว {r['row']}: รหัส {r['code']} ลำดับ {r['seq']} ซ้ำในไฟล์")
        seen.add(key)
    total_qty = sum(r["qty"] for r in rows)
    total_val = sum(r["value"] for r in rows)
    if grand and (abs(grand[0] - total_qty) > 0.01 or abs(grand[1] - total_val) > 1):
        raise ImportFileError(f"ยอดที่อ่านได้ ({total_qty:,.3f} ชิ้น / {total_val:,.2f}) ไม่ตรงกับ Grand Total ในไฟล์ "
                              f"({grand[0]:,.3f} / {grand[1]:,.2f}) — ไม่นำเข้า")

    wo = sum(1 for r in rows if r["doc"])
    kind = "writeoff" if wo == len(rows) else "new" if wo == 0 else "mixed"
    return {"kind": kind, "rows": rows, "total_qty": round(total_qty, 3), "total_value": round(total_val, 2),
            "checked_grand_total": grand is not None}


def plan(cur, rows):
    """จัดกลุ่มแต่ละแถวเทียบกับฐานข้อมูล (อ่านอย่างเดียว)"""
    keys = tuple((r["code"], r["seq"]) for r in rows)
    cur.execute("""SELECT id, asset_code, seq, location_code, name, serial_no, qty, status, is_active
                     FROM assets WHERE (asset_code, seq) IN %s""", (keys,))
    have = {(a["asset_code"], a["seq"]): a for a in cur.fetchall()}

    ids = [a["id"] for a in have.values()]
    scans = {}
    if ids:
        cur.execute("""SELECT DISTINCT ON (sl.asset_id) sl.asset_id, s.branch_id, sl.scanned_at
                         FROM scan_logs sl JOIN audit_sessions s ON s.id = sl.session_id
                        WHERE sl.asset_id = ANY(%s)
                        ORDER BY sl.asset_id, sl.scanned_at DESC""", (ids,))
        scans = {x["asset_id"]: x for x in cur.fetchall()}

    out = {k: [] for k in ("add", "reactivate", "same", "differ", "writeoff", "review", "already", "notfound")}
    for r in rows:
        a = have.get((r["code"], r["seq"]))
        live = a is not None and a["is_active"] is not False
        if not r["doc"]:
            if a is None:
                out["add"].append(r)
            elif not live:
                out["reactivate"].append(r)
            else:
                notes = []
                if (a["location_code"] or "") != r["loc"]:
                    notes.append(f"สาขาในระบบ {a['location_code']} · ในไฟล์ {r['loc']}")
                if abs(float(a["qty"] or 0) - r["qty"]) > 0.001:
                    notes.append(f"จำนวนในระบบ {float(a['qty'] or 0):g} · ในไฟล์ {r['qty']:g}")
                if r["serial"] and r["serial"] != (a["serial_no"] or ""):
                    notes.append(f"Serial ในระบบ {a['serial_no'] or '-'} · ในไฟล์ {r['serial']}")
                out["differ" if notes else "same"].append({**r, "note": " / ".join(notes)})
            continue

        if not live:
            out["notfound"].append(r)
        elif a["status"] != "active":
            out["already"].append(r)
        else:
            notes = []
            if abs(float(a["qty"] or 0) - r["qty"]) > 0.001:
                notes.append(f"จำนวนไม่ตรง: ระบบ {float(a['qty'] or 0):g} · จำหน่าย {r['qty']:g}")
            if (a["location_code"] or "") != r["loc"]:
                notes.append(f"ระบบอยู่สาขา {a['location_code']} · จำหน่ายที่ {r['loc']}")
            s = scans.get(a["id"])
            if s:
                scanned_on = s["scanned_at"].strftime("%Y-%m-%d") if s["scanned_at"] else ""
                if str(s["branch_id"]) != r["loc"]:
                    notes.append(f"สแกนล่าสุดอยู่สาขา {s['branch_id']} ({scanned_on})")
                elif r["wo_date"] and scanned_on > r["wo_date"]:
                    notes.append(f"ยังสแกนเจอ {scanned_on} หลังวันจำหน่าย {r['wo_date']}")
            item = {**r, "id": a["id"], "name": r["name"] or a["name"], "note": " / ".join(notes)}
            out["review" if notes else "writeoff"].append(item)
    return out


def apply(cur, p, batch_id, employee_id, include_review=()):
    """เขียนผลตาม plan (ผู้เรียกเป็นคน commit/rollback)"""
    new_rows = p["add"] + p["reactivate"]
    inserted = 0
    if new_rows:
        branches = sorted({(r["loc"], r["locname"] or r["loc"]) for r in new_rows})
        seen = {}
        for code, name in branches:
            seen.setdefault(code, name)
        psycopg2.extras.execute_values(
            cur, "INSERT INTO branches (id, name) VALUES %s ON CONFLICT (id) DO NOTHING", list(seen.items()))
        values = [(r["code"], r["seq"], f"{r['code']}SEQ{r['seq']}", r["loc"], r["locname"], r["name"], r["status"],
                   r["serial"], r["date"], r["qty"], r["value"], r["dep"], r["nbv"], r["dept"], batch_id)
                  for r in new_rows]
        done = psycopg2.extras.execute_values(cur, """
            INSERT INTO assets (asset_code, seq, qr_key, location_code, location_name, name, status, serial_no,
                                purchase_date, qty, purchase_price, accumulated_dep, net_book_value, department,
                                import_batch_id, is_active, imported_at)
            VALUES %s
            ON CONFLICT (asset_code, seq) DO UPDATE SET
                qr_key = EXCLUDED.qr_key, location_code = EXCLUDED.location_code,
                location_name = EXCLUDED.location_name, name = EXCLUDED.name, status = EXCLUDED.status,
                serial_no = EXCLUDED.serial_no, purchase_date = EXCLUDED.purchase_date, qty = EXCLUDED.qty,
                purchase_price = EXCLUDED.purchase_price, accumulated_dep = EXCLUDED.accumulated_dep,
                net_book_value = EXCLUDED.net_book_value, department = EXCLUDED.department,
                import_batch_id = EXCLUDED.import_batch_id, is_active = true, imported_at = NOW()
            WHERE assets.is_active = false
            RETURNING id
        """, values, template="(%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,NOW())", fetch=True)
        inserted = len(done)

    chosen = set(include_review)
    targets = p["writeoff"] + [r for r in p["review"] if f"{r['code']}|{r['seq']}" in chosen]
    written_off = 0
    if targets:
        values = [(r["id"],
                   f"System Pro จำหน่าย {r['doc']} วันที่ {r['wo_date'] or '-'} รหัส {r['wo_code'] or '-'} [wo:{batch_id}]")
                  for r in targets]
        done = psycopg2.extras.execute_values(cur, f"""
            UPDATE assets AS a
               SET status = 'disposed', write_off_reason = 'other', write_off_remark = v.remark,
                   written_off_by = {cur.mogrify('%s', (employee_id,)).decode()}, written_off_at = NOW()
              FROM (VALUES %s) AS v(id, remark)
             WHERE a.id = v.id AND a.status = 'active'
         RETURNING a.id
        """, values, fetch=True)
        written_off = len(done)
    return {"inserted": inserted, "written_off": written_off}


def summary(parsed, p, limit=300):
    """ผลลัพธ์สำหรับหน้า preview — ตัดรายการยาว ยกเว้น review ที่ต้องส่งครบให้ HQ เลือก"""
    def slim(r):
        return {k: r.get(k) for k in ("code", "seq", "name", "loc", "locname", "qty", "doc", "note")}

    locations = {}
    for r in p["add"] + p["reactivate"]:
        x = locations.setdefault(r["loc"], {"code": r["loc"], "name": r["locname"], "rows": 0})
        x["rows"] += 1
    return {
        "kind": parsed["kind"], "total_rows": len(parsed["rows"]), "total_qty": parsed["total_qty"],
        "total_value": parsed["total_value"], "checked_grand_total": parsed["checked_grand_total"],
        "counts": {k: len(v) for k, v in p.items()},
        "add_by_location": sorted(locations.values(), key=lambda x: x["code"]),
        "lists": {k: [slim(r) for r in (v if k == "review" else v[:limit])]
                  for k, v in p.items() if k in ("add", "differ", "writeoff", "review", "notfound")},
    }
