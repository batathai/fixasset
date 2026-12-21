from fastapi import FastAPI, HTTPException, Depends, Header, UploadFile, File, Form
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from typing import Optional, List, Any
import psycopg2, psycopg2.extras, os, hashlib, secrets, time, uuid, io
from datetime import datetime, date
from dotenv import load_dotenv
import httpx
import xlrd, openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

import json
import systempro_import

load_dotenv()

app = FastAPI(title="Bata Asset Audit API", version="1.2.0")

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "https://batathai.github.io","https://fixasset.batathai.com",
        "http://localhost","http://127.0.0.1",
        # เพิ่ม origin สำหรับทดสอบผ่าน local web server บนเครื่อง (เช่น python3 -m http.server)
        # เดิมมีแค่ "http://localhost" เปล่าๆ (ไม่มี port) ซึ่งเบราว์เซอร์ไม่ถือว่า match กับ
        # "http://localhost:8000" เพราะ CORS เทียบ origin ต้องตรงกันทั้ง scheme+host+port
        "http://localhost:8000","http://127.0.0.1:8000",
        "http://localhost:5500","http://127.0.0.1:5500",  # VSCode Live Server default port
        "http://localhost:3000","http://127.0.0.1:3000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

def get_db():
    conn = psycopg2.connect(os.getenv("DATABASE_URL"), cursor_factory=psycopg2.extras.RealDictCursor)
    try:
        yield conn
    finally:
        conn.close()

sessions = {}

def get_current_user(authorization: str = Header(None)):
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Not authenticated")
    token = authorization.split(" ")[1]
    if token not in sessions:
        raise HTTPException(status_code=401, detail="Invalid or expired token")
    return sessions[token]

# ════════════════════════════════════════════════════════════════
# MODELS
# ════════════════════════════════════════════════════════════════
class LoginRequest(BaseModel):
    employee_id: str
    password: str
    branch_id: str

class ScanLogCreate(BaseModel):
    session_id: int
    qr_key: str
    serial_found: Optional[str] = None
    serial_match: Optional[bool] = None
    condition: str = "good"
    remark: Optional[str] = None
    photo_url: Optional[str] = None
    scanned_department: Optional[str] = None  # Office scan — แผนกที่ auditor ยืนยัน (auto-fill จาก master ได้ แต่แก้ไขได้)
    dept_note: Optional[str] = None            # เหตุผลถ้าแก้ไขแผนกจน mismatch กับ master
    assigned_employee_id: Optional[str] = None    # Office scan — พนักงานที่ asset ชิ้นนี้ถูก assign ให้ (อ้างอิง employees.employee_id)
    assigned_employee_name: Optional[str] = None  # เก็บชื่อ denormalized ไว้ด้วย กันต้อง join ทุกครั้งตอนแสดงผล (ตาม convention เดิมของไฟล์นี้)

class UnmatchedCreate(BaseModel):
    session_id: int
    scanned_qr: str
    serial_no: Optional[str] = None
    name_guess: Optional[str] = None
    photo_url: Optional[str] = None
    remark: Optional[str] = None
    department_guess: Optional[str] = None  # Office scan — asset ไม่มีใน master auditor กรอกแผนกเอง
    assigned_employee_id: Optional[str] = None    # Office scan — พนักงานที่ของชิ้นนี้ถูก assign ให้ (แม้ยังไม่ match กับ asset จริง)
    assigned_employee_name: Optional[str] = None

class SessionCreate(BaseModel):
    branch_id: str
    audit_date: str
    name: Optional[str] = None

class ScanLogUpdate(BaseModel):
    condition: Optional[str] = None
    serial_found: Optional[str] = None
    hq_note: Optional[str] = None
    scanned_department: Optional[str] = None
    dept_mismatch: Optional[bool] = None
    assigned_employee_id: Optional[str] = None
    assigned_employee_name: Optional[str] = None

class AssetLocationUpdate(BaseModel):
    location_code: str

WRITE_OFF_REASONS = {"sold", "donated", "damaged_beyond_repair", "lost", "other"}

class AssetWriteOff(BaseModel):
    reason: str
    remark: Optional[str] = None

class HoldingRow(BaseModel):
    person_name: str
    employee_id: Optional[str] = None   # จับคู่พนักงานได้ → ส่งมาด้วย (ฝั่ง Dashboard จับคู่ชื่อให้)
    started_at: Optional[str] = None    # 'YYYY-MM-DD' หรือ 'YYYY-MM' (จากรหัส Asset / วันที่ซื้อ)
    start_source: Optional[str] = None  # 'asset_summary' | 'asset_code'
    dept_label: Optional[str] = None
    device_type: str                 # Notebook | CPU | Monitor | UPS
    model: Optional[str] = None
    asset_code: Optional[str] = None
    serial_no: Optional[str] = None

class HoldingAssign(BaseModel):
    employee_id: str
    person_name: str
    dept_label: Optional[str] = None
    device_type: str
    model: Optional[str] = None
    asset_code: Optional[str] = None
    serial_no: Optional[str] = None
    started_at: Optional[str] = None

class HoldingReturn(BaseModel):
    ended_at: Optional[str] = None

class HoldingEdit(BaseModel):
    # None = ไม่แก้, "" = ล้างค่า (ใช้กับ model / asset_code)
    device_type: Optional[str] = None
    model: Optional[str] = None
    serial_no: Optional[str] = None
    asset_code: Optional[str] = None
    started_at: Optional[str] = None

class HoldingsImport(BaseModel):
    file_name: Optional[str] = None
    rows: List[HoldingRow]

class ScanLogPatchByQR(BaseModel):
    photo_url: Optional[str] = None
    remark: Optional[str] = None
    serial_found: Optional[str] = None
    serial_match: Optional[bool] = None
    condition: Optional[str] = None
    scanned_department: Optional[str] = None
    dept_note: Optional[str] = None
    assigned_employee_id: Optional[str] = None
    assigned_employee_name: Optional[str] = None
    scanned_qty: Optional[int] = None       # จำนวนที่นับเจอจริง (>=1) — สแกนครั้งแรกนับเป็น 1 เสมอ, PATCH เมื่อมีหลายชิ้น
    qty_confirmed: Optional[bool] = None    # ผู้ใช้กดยืนยันจำนวนเองแล้ว (ใช้แยกจาก "ยังเป็นค่าเริ่มต้น 1")

class UnmatchedUpdate(BaseModel):
    status: str
    hq_note: Optional[str] = None
    matched_asset_code: Optional[str] = None
    serial_no: Optional[str] = None

class MergeSessionsRequest(BaseModel):
    primary_session_id: int
    merge_session_ids: List[int]
    branch_id: str

class ExportExcelRequest(BaseModel):
    title: str                     # เช่น "Overview Report"
    branch_label: str              # เช่น "Homepro Suvarnabhumi (0051435)" หรือ "12 สาขา"
    headers: List[str]
    rows: List[List[Any]]
    filename: str                  # เช่น "overview-0051435-20260716.xlsx"

class EmployeeCreate(BaseModel):
    employee_id: str
    full_name: str
    position: Optional[str] = None
    department_code: Optional[str] = None
    department: Optional[str] = None

class EmployeeUpdate(BaseModel):
    full_name: Optional[str] = None
    position: Optional[str] = None
    department: Optional[str] = None
    is_active: Optional[bool] = None

# ════════════════════════════════════════════════════════════════
# CLOUDINARY HELPERS
# ════════════════════════════════════════════════════════════════
def _cloudinary_public_id(url: str) -> str:
    url = url.split("?")[0]
    if "/upload/" not in url:
        return ""
    after_upload = url.split("/upload/", 1)[1]
    parts = after_upload.split("/")
    if parts[0].startswith("v") and parts[0][1:].isdigit():
        parts = parts[1:]
    path = "/".join(parts)
    if "." in path.rsplit("/", 1)[-1]:
        path = path.rsplit(".", 1)[0]
    return path

def _cloudinary_sign(params: dict, api_secret: str) -> str:
    sorted_params = "&".join(
        f"{k}={v}" for k, v in sorted(params.items())
        if k not in ("file", "api_key", "resource_type")
    )
    return hashlib.sha1(f"{sorted_params}{api_secret}".encode()).hexdigest()

# ════════════════════════════════════════════════════════════════
# SCAN DELETE AUDIT LOG
# ต้องรัน migration_scan_delete_log.sql ใน Neon ก่อน endpoint กลุ่มนี้ถึงจะใช้ได้
# (ตาราง scan_delete_logs ไม่ได้ auto-create ตอน startup ตาม convention เดิมของไฟล์นี้
#  ที่ apply schema change ผ่าน Neon SQL editor เท่านั้น ดู docs/database.md)
# ════════════════════════════════════════════════════════════════
def _record_scan_delete(cur, scan_row, session_id, branch_id, user, source):
    """บันทึกทุกครั้งที่มีการลบ scan_log ไว้ใน scan_delete_logs ก่อน DELETE จริงเสมอ
    scan_row ต้องมี: id, asset_id, asset_code (or None), name (or None), qr_key (or None)
    source: 'hq' | 'branch' — ใช้แยกว่าลบจากฝั่งไหน"""
    cur.execute("""
        INSERT INTO scan_delete_logs
            (scan_log_id, session_id, branch_id, asset_code, asset_name, qr_key,
             deleted_by, deleted_by_role, source)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (
        scan_row.get("id"), session_id, branch_id,
        scan_row.get("asset_code"), scan_row.get("name"), scan_row.get("qr_key"),
        user.get("employee_id") or user.get("full_name") or str(user.get("user_id")),
        user.get("role"), source
    ))

# ════════════════════════════════════════════════════════════════
# AUTO-COVER (2026-12-10): สแกน QR 1 ดวงแล้วระบุจำนวน N → ตัด Master (verify) แถวพี่น้องให้อีก N-1 แถว
# Master เก็บ "1 แถว = 1 ชิ้น" (asset_code เดียวกัน, SEQ ต่างกัน, location เดียวกัน) แต่ QR ที่ติดจริงมีดวงเดียว
# แถวที่ตัดให้อัตโนมัติเก็บ auto_from_scan_id ชี้ไปที่ scan ต้นทาง — ลบ/ลดจำนวนที่ต้นทางแล้วแถวพวกนี้ถูกลบตาม
# (ลบทุกครั้งบันทึก scan_delete_logs ตามกฎ CLAUDE.md ข้อ 5.8)
# ใช้เฉพาะเมื่อ master qty ของแถวที่สแกน <= 1 ; ถ้า master qty > 1 (แถวเดียวแทนหลายชิ้น) ไม่ตัดแถวอื่น แค่เทียบจำนวน
# ════════════════════════════════════════════════════════════════
def _auto_cover_sync(cur, parent_scan_id, session_id, parent_asset_id, qty, user):
    cur.execute("""
        SELECT a.asset_code, a.location_code, a.qr_key, a.qty AS master_qty,
               s.branch_id, s.audit_date,
               (SELECT auto_from_scan_id FROM scan_logs WHERE id = %s) AS parent_auto
        FROM assets a, audit_sessions s
        WHERE a.id = %s AND s.id = %s
    """, (parent_scan_id, parent_asset_id, session_id))
    p = cur.fetchone()
    if not p or p["parent_auto"] is not None:   # แถวที่ตัดอัตโนมัติเองไม่ตัดต่อ
        return {"auto": [], "removed": [], "short": 0}
    master_qty = float(p["master_qty"] or 0)
    need = (int(qty) - 1) if (qty is not None and int(qty) > 1 and master_qty <= 1) else 0
    cur.execute("""
        SELECT sl.id, sl.session_id, a.id AS asset_id, a.asset_code, a.name, a.qr_key, a.seq
        FROM scan_logs sl JOIN assets a ON a.id = sl.asset_id
        WHERE sl.auto_from_scan_id = %s
        ORDER BY a.seq DESC
    """, (parent_scan_id,))
    existing = [dict(r) for r in cur.fetchall()]       # SEQ มากสุดก่อน
    removed = []
    while len(existing) > need:                        # ลดจำนวน → ลบแถว SEQ มากสุดก่อน
        row = existing.pop(0)
        _record_scan_delete(cur, row, row["session_id"], p["branch_id"], user, source="auto-cover")
        cur.execute("DELETE FROM scan_logs WHERE id = %s", (row["id"],))
        removed.append(row["qr_key"])
    short = 0
    missing = need - len(existing)
    if missing > 0:                                    # เพิ่มจำนวน → ตัดแถวที่ยังไม่ถูกสแกน SEQ น้อยสุดก่อน
        cur.execute("""
            SELECT a2.id, a2.qr_key, a2.name FROM assets a2
            WHERE a2.asset_code = %s AND a2.location_code = %s AND a2.id <> %s
              AND a2.status = 'active' AND COALESCE(a2.is_active, true) = true
              AND NOT EXISTS (
                  SELECT 1 FROM scan_logs sl2
                  JOIN audit_sessions s2 ON s2.id = sl2.session_id
                  WHERE sl2.asset_id = a2.id AND s2.branch_id = %s AND s2.audit_date = %s)
            ORDER BY a2.seq
            LIMIT %s
        """, (p["asset_code"], p["location_code"], parent_asset_id, p["branch_id"], p["audit_date"], missing))
        cands = cur.fetchall()
        for c in cands:
            cur.execute("""
                INSERT INTO scan_logs (session_id, asset_id, scanned_by, condition, remark,
                                       scanned_qty, qty_confirmed, auto_from_scan_id)
                VALUES (%s,%s,%s,'good',%s,1,TRUE,%s)
            """, (session_id, c["id"], user["user_id"],
                  "ตัดอัตโนมัติจาก " + str(p["qr_key"]) + " (Qty " + str(qty) + ")", parent_scan_id))
            existing.append({"qr_key": c["qr_key"], "name": c["name"]})
        short = missing - len(cands)                   # Master มีแถวว่างให้ตัดไม่พอ
    return {"auto": [{"qr_key": r["qr_key"], "name": r["name"]} for r in existing],
            "removed": removed, "short": short}

def _delete_auto_children(cur, parent_scan_id, branch_id, user, source):
    """ลบแถวที่ตัดอัตโนมัติจาก scan ต้นทางนี้ (บันทึก audit ก่อน) — คืนรายการ qr_key ที่ลบ"""
    cur.execute("""
        SELECT sl.id, sl.session_id, a.id AS asset_id, a.asset_code, a.name, a.qr_key
        FROM scan_logs sl JOIN assets a ON a.id = sl.asset_id
        WHERE sl.auto_from_scan_id = %s
    """, (parent_scan_id,))
    keys = []
    for r in cur.fetchall():
        row = dict(r)
        _record_scan_delete(cur, row, row["session_id"], branch_id, user, source=source)
        cur.execute("DELETE FROM scan_logs WHERE id = %s", (row["id"],))
        keys.append(row["qr_key"])
    return keys

# ════════════════════════════════════════════════════════════════
# AUTH
# ════════════════════════════════════════════════════════════════
@app.post("/auth/login")
def login(req: LoginRequest, db=Depends(get_db)):
    cur = db.cursor()
    cur.execute("SELECT id, full_name, role, password_hash FROM users WHERE email = %s AND is_active = true", (req.employee_id,))
    user = cur.fetchone()
    pw_hash = hashlib.sha256(req.password.encode()).hexdigest()
    if not user:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    if not user["password_hash"]:
        cur.execute("UPDATE users SET password_hash = %s WHERE id = %s", (pw_hash, user["id"]))
        db.commit()
    elif user["password_hash"] != pw_hash:
        raise HTTPException(status_code=401, detail="Invalid credentials")
    token = secrets.token_hex(32)
    sessions[token] = {"user_id": user["id"], "employee_id": req.employee_id, "branch_id": req.branch_id, "full_name": user["full_name"], "role": user["role"]}
    return {"token": token, "employee_id": req.employee_id, "full_name": user["full_name"], "branch_id": req.branch_id, "role": user["role"]}

@app.post("/auth/logout")
def logout(authorization: str = Header(None)):
    if authorization and authorization.startswith("Bearer "):
        sessions.pop(authorization.split(" ")[1], None)
    return {"ok": True}

# ════════════════════════════════════════════════════════════════
# ASSETS
# ════════════════════════════════════════════════════════════════
@app.get("/assets/lookup/{qr_key}")
def lookup_asset(qr_key: str, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("SELECT * FROM assets WHERE qr_key = %s", (qr_key,))
    asset = cur.fetchone()
    if not asset:
        return {"found": False, "qr_key": qr_key}
    return {"found": True, "asset": dict(asset)}

@app.get("/assets/branch/{branch_id}")
def assets_by_branch(branch_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    # ดึง master list ทั้งหมดของ branch (ใช้ location_code)
    cur.execute("""
        SELECT id, qr_key, asset_code, seq, name, serial_no,
               purchase_date, status, location_code, department
        FROM assets
        WHERE location_code = %s AND status = 'active' AND COALESCE(is_active, true) = true
        ORDER BY asset_code, seq
    """, (branch_id,))
    rows = cur.fetchall()

    # Fallback: ถ้าได้น้อยกว่า 10 ให้ดึงจาก scan_logs ที่ branch นี้เคย scan
    if len(rows) < 10:
        cur.execute("""
            SELECT DISTINCT a.id, a.qr_key, a.asset_code, a.seq, a.name,
                   a.serial_no, a.purchase_date, a.status, a.location_code, a.department
            FROM assets a
            JOIN scan_logs sl ON sl.asset_id = a.id
            JOIN audit_sessions s ON s.id = sl.session_id
            WHERE s.branch_id = %s AND COALESCE(a.is_active, true) = true
            UNION
            SELECT id, qr_key, asset_code, seq, name, serial_no,
                   purchase_date, status, location_code, department
            FROM assets
            WHERE location_code = %s AND COALESCE(is_active, true) = true
            ORDER BY asset_code, seq
        """, (branch_id, branch_id))
        rows = cur.fetchall()

    return {"assets": [dict(r) for r in rows]}

@app.get("/assets/branch/{branch_id}/departments")
def departments_by_branch(branch_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    """รายชื่อแผนกทั้งหมดที่มีจริงใน asset master ของ location นี้ — ใช้ทำ dropdown
    ในหน้า Office Scan (ดึงจากข้อมูลจริงหลัง import ไม่ใช่ list ที่ตั้งไว้ล่วงหน้า)"""
    cur = db.cursor()
    cur.execute("""
        SELECT DISTINCT department FROM assets
        WHERE location_code = %s AND COALESCE(is_active, true) = true
          AND department IS NOT NULL AND department != ''
        ORDER BY department
    """, (branch_id,))
    return {"departments": [r["department"] for r in cur.fetchall()]}

# ════════════════════════════════════════════════════════════════
# EMPLOYEES
# ต้องรัน migration_employees.sql ใน Neon ก่อน endpoint กลุ่มนี้ถึงจะใช้ได้
# (สร้างตาราง employees + employee_import_batches + เพิ่มคอลัมน์
#  assigned_employee_id / assigned_employee_name ใน scan_logs)
#
# ใช้แยกจากตาราง assets/department โดยสิ้นเชิง — office.html เลือก "แผนก" ก่อน
# (จาก dropdown แผนกคงที่ใน office.html) แล้วค่อยเลือก "พนักงาน" ที่กรองตามแผนกนั้น
# จากตารางนี้ เพื่อบันทึกว่า asset ชิ้นนี้ถูก assign ให้ใคร
# ════════════════════════════════════════════════════════════════
EMPLOYEE_EXPECTED_COLUMNS = ["Employee ID", "Name", "Position", "Department", "Department Code"]

def _parse_employee_excel(content: bytes, filename: str):
    """อ่านไฟล์ .xls/.xlsx รายชื่อพนักงาน (Employee ID, Name, Position, Department, Department Code)
    คืน list of dict ที่ map เป็นชื่อ column ของตาราง employees แล้ว"""
    rows_out = []

    def _row_to_dict(values):
        if not values or not str(values[0]).strip():
            return None
        if str(values[0]).strip().lower() in ("grand total", "employee id"):
            return None
        employee_id = str(values[0]).strip()
        full_name   = str(values[1]).strip() if len(values) > 1 and values[1] else ""
        position    = str(values[2]).strip() if len(values) > 2 and values[2] else None
        department  = str(values[3]).strip() if len(values) > 3 and values[3] else None
        department_code = str(values[4]).strip() if len(values) > 4 and values[4] not in (None, "") else None
        if not employee_id:
            return None
        return {
            "employee_id": employee_id, "full_name": full_name, "position": position,
            "department": department, "department_code": department_code,
        }

    if filename.lower().endswith(".xls"):
        wb = xlrd.open_workbook(file_contents=content)
        sheet = wb.sheet_by_index(0)
        for r in range(1, sheet.nrows):
            d = _row_to_dict(sheet.row_values(r))
            if d:
                rows_out.append(d)
    elif filename.lower().endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        sheet = wb.worksheets[0]
        for row in sheet.iter_rows(min_row=2, values_only=True):
            d = _row_to_dict(list(row))
            if d:
                rows_out.append(d)
    else:
        raise HTTPException(status_code=400, detail="รองรับเฉพาะไฟล์ .xls หรือ .xlsx เท่านั้น")

    if not rows_out:
        raise HTTPException(status_code=400, detail="ไม่พบข้อมูลในไฟล์ (หรือไฟล์ว่างเปล่า)")
    return rows_out


@app.get("/employees/department/{department}")
def employees_by_department(department: str, db=Depends(get_db), user=Depends(get_current_user)):
    """รายชื่อพนักงานในแผนกนี้ — ใช้ทำ dropdown ที่ 2 ในหน้า Office Scan
    (dropdown แรกเลือกแผนกก่อน แล้วค่อยกรองพนักงานด้วย endpoint นี้)"""
    cur = db.cursor()
    cur.execute("""
        SELECT employee_id, full_name, position FROM employees
        WHERE (UPPER(TRIM(COALESCE(department_code, ''))) = UPPER(TRIM(%s))
               OR UPPER(TRIM(COALESCE(department, ''))) = UPPER(TRIM(%s)))
          AND COALESCE(is_active, true) = true
        ORDER BY full_name
    """, (department, department))
    return {"employees": [dict(r) for r in cur.fetchall()]}


@app.get("/hq/employees")
def hq_get_all_employees(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("""
        SELECT id, employee_id, full_name, position, department, department_code,
               is_active, imported_at
        FROM employees
        ORDER BY COALESCE(department_code, department), full_name
    """)
    rows = [dict(r) for r in cur.fetchall()]
    return {"total": len(rows), "employees": rows}


@app.post("/hq/employees")
def hq_create_employee(req: EmployeeCreate, db=Depends(get_db), user=Depends(get_current_user)):
    """เพิ่มพนักงานทีละคน (ฟิลด์เดียวกับไฟล์ HR: Employee ID, Name, Position, Department, Department Code)
    - รหัสซ้ำกับคนที่ยัง active = 409 (ไม่เขียนทับ)
    - รหัสซ้ำกับคนที่ถูกปิดใช้งาน (soft delete) = เปิดใช้งานกลับและอัปเดตข้อมูลตามที่กรอก"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    eid = (req.employee_id or "").strip()
    name = " ".join((req.full_name or "").split())
    if not eid or not name:
        raise HTTPException(status_code=400, detail="ต้องกรอก Employee ID และชื่อ-นามสกุล")
    if len(eid) > 30 or any(ch.isspace() for ch in eid):
        raise HTTPException(status_code=400, detail="Employee ID ต้องไม่เกิน 30 ตัวอักษรและไม่มีช่องว่าง")
    if len(name) > 200:
        raise HTTPException(status_code=400, detail="ชื่อยาวเกินไป")
    position = (req.position or "").strip() or None
    code = (req.department_code or "").strip().upper() or None
    dept = (req.department or "").strip() or code
    cur = db.cursor()
    try:
        cur.execute("SELECT employee_id, full_name, is_active FROM employees WHERE lower(employee_id) = lower(%s)", (eid,))
        row = cur.fetchone()
        reactivated = False
        if row and row["is_active"] is not False:
            raise HTTPException(status_code=409, detail=f"Employee ID {row['employee_id']} มีอยู่แล้ว ({row['full_name']})")
        if row:
            cur.execute("""UPDATE employees SET full_name=%s, position=%s, department=%s, department_code=%s,
                           is_active=true, imported_at=NOW() WHERE employee_id=%s""",
                        (name, position, dept, code, row["employee_id"]))
            eid = row["employee_id"]
            reactivated = True
        else:
            cur.execute("""INSERT INTO employees (employee_id, full_name, position, department, department_code, is_active, imported_at)
                           VALUES (%s,%s,%s,%s,%s,true,NOW())""", (eid, name, position, dept, code))
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"เพิ่มพนักงานไม่สำเร็จ: {e}")
    return {"ok": True, "employee_id": eid, "reactivated": reactivated}


@app.patch("/hq/employees/{employee_id}")
def hq_update_employee(employee_id: str, req: EmployeeUpdate, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    fields, values = [], []
    if req.full_name is not None: fields.append("full_name = %s"); values.append(req.full_name)
    if req.position is not None: fields.append("position = %s"); values.append(req.position)
    if req.department is not None: fields.append("department = %s"); values.append(req.department)
    if req.is_active is not None: fields.append("is_active = %s"); values.append(req.is_active)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    values.append(employee_id)
    cur.execute(f"UPDATE employees SET {', '.join(fields)} WHERE employee_id = %s RETURNING id", values)
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Employee not found")
    db.commit()
    return {"ok": True, "employee_id": employee_id}


@app.delete("/hq/employees/{employee_id}")
def hq_deactivate_employee(employee_id: str, db=Depends(get_db), user=Depends(get_current_user)):
    """Soft delete เท่านั้น (is_active=false) — ตาม convention เดียวกับ asset undo import
    เพื่อไม่ให้ scan_logs.assigned_employee_id ที่อ้างอิงพนักงานคนนี้กลายเป็น dangling reference"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("UPDATE employees SET is_active = false WHERE employee_id = %s RETURNING id", (employee_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Employee not found")
    db.commit()
    return {"ok": True, "employee_id": employee_id}


@app.post("/hq/employees/import/preview")
async def hq_import_employees_preview(file: UploadFile = File(...), user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    content = await _read_upload_with_size_limit(file)
    rows = _parse_employee_excel(content, file.filename)

    cur = db.cursor()
    ids = [r["employee_id"] for r in rows]
    if ids:
        cur.execute("SELECT employee_id FROM employees WHERE employee_id IN %s AND COALESCE(is_active, true) = true", (tuple(ids),))
        existing = {r["employee_id"] for r in cur.fetchall()}
    else:
        existing = set()

    preview = [{**r, "duplicate": r["employee_id"] in existing} for r in rows]
    depts = sorted({(r["department_code"] or r["department"]) for r in rows if (r["department_code"] or r["department"])})

    return {"file_name": file.filename, "total_rows": len(rows),
            "duplicate_count": sum(1 for p in preview if p["duplicate"]),
            "departments_found": depts,
            "rows": preview}


@app.post("/hq/employees/import/confirm")
async def hq_import_employees_confirm(file: UploadFile = File(...), user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    content = await _read_upload_with_size_limit(file)
    rows = _parse_employee_excel(content, file.filename)

    batch_id = uuid.uuid4().hex
    cur = db.cursor()
    inserted = updated = 0
    try:
        for r in rows:
            cur.execute("""
                INSERT INTO employees
                    (employee_id, full_name, position, department, department_code,
                     import_batch_id, is_active, imported_at)
                VALUES (%s,%s,%s,%s,%s,%s,true,NOW())
                ON CONFLICT (employee_id) DO UPDATE SET
                    full_name = EXCLUDED.full_name,
                    position = EXCLUDED.position,
                    department = EXCLUDED.department,
                    department_code = EXCLUDED.department_code,
                    import_batch_id = EXCLUDED.import_batch_id,
                    is_active = true,
                    imported_at = NOW()
            """, (r["employee_id"], r["full_name"], r["position"], r["department"],
                  r["department_code"], batch_id))
            # rowcount ไม่แยกชัดเจนว่า insert หรือ update ตอน ON CONFLICT DO UPDATE
            # (Postgres คืน 1 เสมอไม่ว่ากรณีไหน) เลยนับรวมเป็น "processed" แทนแยก inserted/updated
            inserted += 1

        cur.execute("""
            INSERT INTO employee_import_batches (batch_id, file_name, row_count, imported_by, status)
            VALUES (%s,%s,%s,%s,'active')
        """, (batch_id, file.filename, inserted, user["employee_id"]))
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import ล้มเหลว ไม่มีข้อมูลเข้าระบบ: {e}")

    return {"ok": True, "batch_id": batch_id, "processed": inserted}


# ── อุปกรณ์ที่พนักงานควรถือ (import จากไฟล์ User Asset List) ─────────────────────────────
# ตาราง employee_holdings (migration_employee_holdings.sql) — ฝั่ง Dashboard เอา serial/เลข Asset ไปเทียบกับ Asset Summary เอง
HOLDING_DEVICE_TYPES = ("Notebook", "CPU", "Monitor", "UPS")
_HOLD_COLS = "id, person_name, employee_id, dept_label, device_type, model, asset_code, serial_no, asset_key, started_at, start_source, ended_at, ended_reason"

def _holding_key(serial, code):
    """กุญแจตามรอยอุปกรณ์ข้ามผู้ถือ: Serial (พิมพ์ใหญ่ ไม่มีช่องว่าง) ก่อน ไม่มีค่อยใช้เลข Asset (แก้ COMO→COM0)
    เลข Asset ที่ไม่มีส่วน SEQ ใช้ร่วมกันได้หลายเครื่อง (เช่น COM012025120001) จึงไม่ใช้เป็นกุญแจ — คืน None"""
    sn = "".join((serial or "").split()).upper()
    if sn:
        return sn
    cd = "".join((code or "").split()).upper()
    if cd.startswith("COMO"):
        cd = "COM0" + cd[4:]
    return cd if "SEQ" in cd else None

def _parse_hold_date(v):
    if not v:
        return None
    v = v.strip()
    try:
        if len(v) == 7:
            return datetime.strptime(v + "-01", "%Y-%m-%d").date()
        return datetime.strptime(v[:10], "%Y-%m-%d").date()
    except ValueError:
        return None

def _open_holdings_for(cur, key, person_name, device_type, model):
    """แถวที่ 'ถืออยู่' ของอุปกรณ์ชิ้นนี้ (ไม่รู้กุญแจ = เทียบด้วยชื่อคน+ประเภท+รุ่น)"""
    if key:
        cur.execute("""SELECT id, person_name, employee_id FROM employee_holdings
                       WHERE asset_key = %s AND ended_at IS NULL AND COALESCE(is_active, true) = true""", (key,))
    else:
        cur.execute("""SELECT id, person_name, employee_id FROM employee_holdings
                       WHERE asset_key IS NULL AND lower(person_name) = lower(%s) AND device_type = %s
                         AND COALESCE(model, '') = %s AND ended_at IS NULL AND COALESCE(is_active, true) = true""",
                    (person_name, device_type, model or ""))
    return cur.fetchall()

def _same_holder(row, employee_id, person_name):
    if employee_id and row["employee_id"]:
        return row["employee_id"] == employee_id
    return (row["person_name"] or "").strip().lower() == (person_name or "").strip().lower()

def _put_holding(cur, user, r, source_when_new):
    """บันทึกการถือครอง 1 ชิ้น: ถ้าคนเดิมถืออยู่แล้ว → แค่อัปเดตรายละเอียด; ถ้าถืออยู่กับคนอื่น → ปิดรายการเก่า (transfer) แล้วเปิดใหม่
    คืน (ผลลัพธ์, ชื่อผู้ถือเดิมถ้าโอน)"""
    name, emp_id, dtype = r["person_name"], r.get("employee_id"), r["device_type"]
    key = _holding_key(r.get("serial_no"), r.get("asset_code"))
    existing = _open_holdings_for(cur, key, name, dtype, r.get("model"))
    same = [e for e in existing if _same_holder(e, emp_id, name)]
    if same:
        cur.execute("""UPDATE employee_holdings SET model = COALESCE(%s, model), asset_code = COALESCE(%s, asset_code),
                       serial_no = COALESCE(%s, serial_no), employee_id = COALESCE(%s, employee_id),
                       dept_label = COALESCE(%s, dept_label), asset_key = COALESCE(asset_key, %s) WHERE id = %s""",
                    (r.get("model"), r.get("asset_code"), r.get("serial_no"), emp_id, r.get("dept_label"), key, same[0]["id"]))
        return "unchanged", None
    prev = None
    for e in existing:
        cur.execute("UPDATE employee_holdings SET ended_at = %s, ended_reason = 'transfer' WHERE id = %s", (date.today(), e["id"]))
        prev = e["person_name"]
    started = date.today() if existing else r.get("started_at")
    source = "transfer" if existing else source_when_new
    cur.execute("""INSERT INTO employee_holdings
            (person_name, employee_id, dept_label, device_type, model, asset_code, serial_no, asset_key,
             started_at, start_source, recorded_by, import_batch_id, is_active, imported_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,NOW())""",
        (name, emp_id, r.get("dept_label"), dtype, r.get("model"), r.get("asset_code"), r.get("serial_no"), key,
         started, source, user["employee_id"], r.get("batch_id")))
    return ("transferred" if existing else "new"), prev

@app.get("/hq/employee-holdings")
def hq_get_employee_holdings(db=Depends(get_db), user=Depends(get_current_user)):
    """คืนทั้ง 'ถืออยู่' (ended_at = null) และประวัติที่เลิกถือแล้ว — ฝั่ง Dashboard แยกเอง"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute(f"SELECT {_HOLD_COLS} FROM employee_holdings WHERE COALESCE(is_active, true) = true ORDER BY id")
    rows = [dict(r) for r in cur.fetchall()]
    return {"total": len(rows), "holdings": rows}

@app.post("/hq/employee-holdings/import")
def hq_import_employee_holdings(req: HoldingsImport, db=Depends(get_db), user=Depends(get_current_user)):
    """รวมข้อมูลจากไฟล์ User Asset List เข้าสมุดประวัติ (ไม่ลบของเดิม):
    คนเดิมถืออยู่แล้ว = ไม่เปลี่ยน · อุปกรณ์เดิมแต่ไฟล์ระบุคนใหม่ = ปิดรายการเก่า (ended_at = วันนี้) แล้วเปิดใหม่ · ชิ้นใหม่ = เปิดรายการ"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if not req.rows:
        raise HTTPException(status_code=400, detail="ไม่มีข้อมูลให้ import")
    if len(req.rows) > 5000:
        raise HTTPException(status_code=400, detail="ข้อมูลเกิน 5,000 แถว")
    batch_id = uuid.uuid4().hex
    counts = {"new": 0, "unchanged": 0, "transferred": 0, "skipped": 0}
    seen = set()
    cur = db.cursor()
    try:
        for r in req.rows:
            name = (r.person_name or "").strip()
            if not name or r.device_type not in HOLDING_DEVICE_TYPES:
                counts["skipped"] += 1
                continue
            d = {"person_name": name, "employee_id": (r.employee_id or "").strip() or None,
                 "dept_label": (r.dept_label or "").strip() or None, "device_type": r.device_type,
                 "model": (r.model or "").strip() or None, "asset_code": (r.asset_code or "").strip() or None,
                 "serial_no": (r.serial_no or "").strip() or None, "started_at": _parse_hold_date(r.started_at),
                 "batch_id": batch_id}
            dk = (_holding_key(d["serial_no"], d["asset_code"]) or f"{name}|{d['device_type']}|{d['model']}", d["employee_id"] or name.lower())
            if dk in seen:
                counts["skipped"] += 1
                continue
            seen.add(dk)
            result, _prev = _put_holding(cur, user, d, r.start_source if r.start_source in ("asset_summary", "asset_code") else "asset_code")
            counts[result] += 1
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import ล้มเหลว ไม่มีข้อมูลเปลี่ยนแปลง: {e}")
    return {"ok": True, "batch_id": batch_id, **counts}

@app.post("/hq/employee-holdings/assign")
def hq_assign_employee_holding(req: HoldingAssign, db=Depends(get_db), user=Depends(get_current_user)):
    """HQ เลือก Asset ให้ผู้ถือครอง — ถ้าอุปกรณ์ชิ้นนี้ถืออยู่กับคนอื่น ระบบปิดรายการเก่าให้อัตโนมัติ (เก็บเป็นประวัติ)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if req.device_type not in HOLDING_DEVICE_TYPES:
        raise HTTPException(status_code=400, detail="device_type ต้องเป็น Notebook / CPU / Monitor / UPS")
    if not _holding_key(req.serial_no, req.asset_code):
        raise HTTPException(status_code=400, detail="ต้องมี Serial หรือเลข Asset ที่มีส่วน SEQ (เช่น COM012022090002SEQ002) เพื่อใช้ตามรอยอุปกรณ์")
    d = {"person_name": req.person_name.strip(), "employee_id": req.employee_id.strip(),
         "dept_label": (req.dept_label or "").strip() or None, "device_type": req.device_type,
         "model": (req.model or "").strip() or None, "asset_code": (req.asset_code or "").strip() or None,
         "serial_no": (req.serial_no or "").strip() or None, "started_at": _parse_hold_date(req.started_at) or date.today()}
    cur = db.cursor()
    try:
        result, prev = _put_holding(cur, user, d, "manual")
        if result == "unchanged":
            db.rollback()
            raise HTTPException(status_code=409, detail="พนักงานคนนี้ถืออุปกรณ์ชิ้นนี้อยู่แล้ว")
        db.commit()
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"บันทึกไม่สำเร็จ: {e}")
    return {"ok": True, "result": result, "previous_holder": prev}

@app.post("/hq/employee-holdings/{holding_id}/return")
def hq_return_employee_holding(holding_id: int, req: HoldingReturn, db=Depends(get_db), user=Depends(get_current_user)):
    """รับคืนอุปกรณ์ (ปิดรายการที่ถืออยู่ — ไม่ลบ เก็บเป็นประวัติ)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("""UPDATE employee_holdings SET ended_at = %s, ended_reason = 'return'
                   WHERE id = %s AND ended_at IS NULL AND COALESCE(is_active, true) = true RETURNING id""",
                (_parse_hold_date(req.ended_at) or date.today(), holding_id))
    if not cur.fetchone():
        db.rollback()
        raise HTTPException(status_code=404, detail="ไม่พบรายการที่ถืออยู่ (อาจถูกรับคืนไปแล้ว)")
    db.commit()
    return {"ok": True, "id": holding_id}

@app.patch("/hq/employee-holdings/{holding_id}")
def hq_edit_employee_holding(holding_id: int, req: HoldingEdit, db=Depends(get_db), user=Depends(get_current_user)):
    """แก้ไขรายละเอียดรายการถือครอง (แก้ที่คีย์ผิด/เพิ่ม Serial-เลข Asset ที่เพิ่งหาเจอ/ปรับวันเริ่มถือ)
    ถ้าจะ 'เปลี่ยนเครื่อง' ให้ใช้ return + assign เพื่อให้เก็บเป็นประวัติ ไม่ใช่แก้ทับ"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if req.device_type is not None and req.device_type not in HOLDING_DEVICE_TYPES:
        raise HTTPException(status_code=400, detail="device_type ต้องเป็น Notebook / CPU / Monitor / UPS")
    cur = db.cursor()
    cur.execute("""SELECT id, device_type, model, serial_no, asset_code, asset_key, started_at, ended_at
                   FROM employee_holdings WHERE id = %s AND COALESCE(is_active, true) = true""", (holding_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="ไม่พบรายการถือครอง")
    pick = lambda new, old: old if new is None else ((new.strip() or None))
    serial = pick(req.serial_no, row["serial_no"])
    code = pick(req.asset_code, row["asset_code"])
    model = pick(req.model, row["model"])
    dtype = req.device_type or row["device_type"]
    key = _holding_key(serial, code)
    if not key:
        raise HTTPException(status_code=400, detail="ต้องมี Serial หรือเลข Asset ที่มีส่วน SEQ อย่างน้อยหนึ่งอย่าง")
    started = row["started_at"]
    source_sql = ""
    if req.started_at is not None:
        started = _parse_hold_date(req.started_at)
        if not started:
            raise HTTPException(status_code=400, detail="วันที่ต้องเป็น YYYY-MM-DD หรือ YYYY-MM")
        source_sql = ", start_source = 'manual'"
    if row["ended_at"] is None and key != row["asset_key"]:
        cur.execute("""SELECT person_name FROM employee_holdings
                       WHERE asset_key = %s AND ended_at IS NULL AND id <> %s AND COALESCE(is_active, true) = true""", (key, holding_id))
        other = cur.fetchone()
        if other:
            raise HTTPException(status_code=409, detail=f"อุปกรณ์ชิ้นนี้ ({key}) ถืออยู่กับ {other['person_name']} — ใช้ \"มอบ Asset\" เพื่อโอนแทนการแก้ทับ")
    if started and row["ended_at"] and started > row["ended_at"]:
        raise HTTPException(status_code=400, detail="วันเริ่มถือต้องไม่หลังวันสิ้นสุด")
    cur.execute(f"""UPDATE employee_holdings SET device_type = %s, model = %s, serial_no = %s, asset_code = %s,
                    asset_key = %s, started_at = %s{source_sql} WHERE id = %s""",
                (dtype, model, serial, code, key, started, holding_id))
    db.commit()
    return {"ok": True, "id": holding_id, "asset_key": key}

@app.delete("/hq/employee-holdings/{holding_id}")
def hq_delete_employee_holding(holding_id: int, restore_previous: bool = False, db=Depends(get_db), user=Depends(get_current_user)):
    """ลบรายการถือครองที่บันทึกผิดคนทิ้งถาวร (ไม่เก็บประวัติ ไม่มี audit log ตามที่ผู้ใช้ต้องการ)
    restore_previous=true: ถ้ารายการนี้ถูกสร้างจากการโอน และรายการก่อนหน้าของอุปกรณ์เดียวกันถูกปิดด้วย 'transfer'
    → เปิดรายการก่อนหน้ากลับมาเป็น 'ถืออยู่' (ended_at/ended_reason = NULL)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("""SELECT id, asset_key, ended_at, start_source FROM employee_holdings
                   WHERE id = %s AND COALESCE(is_active, true) = true""", (holding_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="ไม่พบรายการถือครอง (อาจถูกลบไปแล้ว)")
    restored = None
    if restore_previous and row["ended_at"] is None and row["asset_key"]:
        cur.execute("""SELECT id FROM employee_holdings
                       WHERE asset_key = %s AND id < %s AND ended_reason = 'transfer' AND ended_at IS NOT NULL
                         AND COALESCE(is_active, true) = true ORDER BY id DESC LIMIT 1""", (row["asset_key"], holding_id))
        prev = cur.fetchone()
        if prev:
            cur.execute("UPDATE employee_holdings SET ended_at = NULL, ended_reason = NULL WHERE id = %s", (prev["id"],))
            restored = prev["id"]
    cur.execute("DELETE FROM employee_holdings WHERE id = %s", (holding_id,))
    db.commit()
    return {"ok": True, "id": holding_id, "restored_id": restored}


# ════════════════════════════════════════════════════════════════
# AUDIT SESSIONS
# audit_sessions columns: id, name, branch_id, audit_date,
#                         started_by, status, created_at, closed_at
# ════════════════════════════════════════════════════════════════
@app.post("/sessions")
def create_session(req: SessionCreate, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    name = req.name or f"Audit {req.branch_id} {req.audit_date}"
    # 2026-12-10: วันนั้นสาขาปิดงานแล้ว (มี session done และไม่มี session ที่ยังเปิดอยู่) → ห้ามสร้าง session ใหม่ตอน login
    # คืน session ที่ปิดแล้วพร้อม closed=True ให้เครื่องสแกนล็อกหน้าจอ (ดูอย่างเดียว) — ถ้าจะสแกนต่อ HQ ต้องสั่ง
    # "เปิดรอบตรวจใหม่" ผ่าน PATCH /hq/sessions/{id}/reopen ส่วนวันถัดไป (audit_date ใหม่) จะสร้างรอบใหม่ให้เองตามปกติ
    cur.execute("SELECT 1 FROM audit_sessions WHERE branch_id = %s AND audit_date = %s AND status != 'done' LIMIT 1",
                (req.branch_id, req.audit_date))
    if not cur.fetchone():
        cur.execute("SELECT id FROM audit_sessions WHERE branch_id = %s AND audit_date = %s AND status = 'done' ORDER BY id DESC LIMIT 1",
                    (req.branch_id, req.audit_date))
        done = cur.fetchone()
        if done:
            return {"session_id": done["id"], "reused": True, "closed": True, "status": "done"}
    # FIX (race condition): เดิมเช็คด้วย SELECT ก่อนแล้วค่อย INSERT แยกกัน 2 query
    # ถ้า Audit A กับ B login พร้อมกันเป๊ะๆ ทั้งคู่ SELECT ไม่เจอ session เดิมพร้อมกันได้
    # แล้ว INSERT ซ้ำกันทั้งคู่ -> ได้ session คนละอัน ทั้งที่ควรเป็น session เดียวกัน
    # แก้โดยใช้ INSERT...ON CONFLICT กับ partial unique index
    # idx_unique_open_session_per_branch_day (ดู migration_session_uniqueness.sql)
    # ซึ่ง Postgres รับประกัน atomicity ระดับ DB ให้เอง ไม่ต้องพึ่ง check-then-act ฝั่งแอปอีกต่อไป
    cur.execute("""
        INSERT INTO audit_sessions (name, branch_id, audit_date, started_by, status)
        VALUES (%s,%s,%s,%s,'open')
        ON CONFLICT (branch_id, audit_date) WHERE status != 'done' DO NOTHING
        RETURNING id
    """, (name, req.branch_id, req.audit_date, user["user_id"]))
    row = cur.fetchone()
    if row:
        db.commit()
        return {"session_id": row["id"], "reused": False}
    # เกิด conflict แปลว่ามี session เดิมอยู่แล้ว (อาจเป็นเพราะอีกคน insert ไปก่อนเสี้ยววินาที) -> ดึงมาใช้ร่วมกัน
    cur.execute("SELECT id FROM audit_sessions WHERE branch_id = %s AND audit_date = %s AND status != 'done'", (req.branch_id, req.audit_date))
    existing = cur.fetchone()
    db.commit()
    return {"session_id": existing["id"], "reused": True}

class SessionReopenRequest(BaseModel):
    reason: str

@app.patch("/hq/sessions/{session_id}/reopen")
def hq_reopen_session(session_id: int, req: SessionReopenRequest, db=Depends(get_db), user=Depends(get_current_user)):
    """HQ เปิดรอบตรวจที่ปิดแล้วกลับมาสแกนต่อ (session เดิม ผลสแกนเดิมอยู่ครบ) — ต้องระบุเหตุผล และบันทึกลง session_reopen_logs
    (ต้องรัน migration_session_reopen_log.sql ใน Neon ก่อน)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    reason = (req.reason or "").strip()
    if len(reason) < 3:
        raise HTTPException(status_code=400, detail="กรุณาระบุเหตุผลที่เปิดรอบตรวจใหม่")
    cur = db.cursor()
    cur.execute("SELECT id, branch_id, audit_date, status FROM audit_sessions WHERE id = %s", (session_id,))
    s = cur.fetchone()
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")
    if s["status"] != "done":
        raise HTTPException(status_code=409, detail="Session นี้ยังไม่ได้ปิดงาน")
    cur.execute("SELECT id FROM audit_sessions WHERE branch_id = %s AND audit_date = %s AND status != 'done' LIMIT 1",
                (s["branch_id"], s["audit_date"]))
    if cur.fetchone():
        raise HTTPException(status_code=409, detail="สาขานี้มี session อื่นที่เปิดอยู่ในวันเดียวกันแล้ว")
    cur.execute("UPDATE audit_sessions SET status='on_process', closed_at=NULL WHERE id = %s", (session_id,))
    cur.execute("""INSERT INTO session_reopen_logs (session_id, branch_id, reopened_by, reason)
                   VALUES (%s,%s,%s,%s)""",
                (session_id, s["branch_id"], user.get("employee_id") or user.get("full_name") or str(user.get("user_id")), reason))
    db.commit()
    return {"ok": True, "session_id": session_id}

@app.get("/sessions/{session_id}/progress")
def session_progress(session_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("""
        SELECT
            s.id AS session_id, s.branch_id, s.name, s.status, s.audit_date,
            s.created_at, s.closed_at,
            COUNT(sl.id) AS scanned_count,
            (SELECT COUNT(*) FROM assets a
             WHERE a.location_code = s.branch_id AND a.status = 'active') AS total_assets,
            (SELECT COUNT(*) FROM unmatched_assets ua WHERE ua.session_id = s.id AND ua.status = 'pending') AS unmatched_count
        FROM audit_sessions s
        LEFT JOIN scan_logs sl ON sl.session_id = s.id
        WHERE s.id = %s
        GROUP BY s.id, s.branch_id, s.name, s.status, s.audit_date, s.created_at, s.closed_at
    """, (session_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Session not found")
    return dict(row)

@app.patch("/sessions/{session_id}/close")
def close_session(session_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("UPDATE audit_sessions SET status='done', closed_at=now() WHERE id=%s RETURNING id", (session_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Session not found")
    db.commit()
    return {"ok": True}

# ════════════════════════════════════════════════════════════════
# SCAN LOGS
# scan_logs columns: id, session_id, asset_id, scanned_by,
#   scanned_at, serial_verified, serial_match, serial_found,
#   condition, remark, photo_url, hq_note, updated_at
# ════════════════════════════════════════════════════════════════
@app.post("/scans")
def create_scan(req: ScanLogCreate, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("SELECT id, department FROM assets WHERE qr_key = %s", (req.qr_key,))
    asset = cur.fetchone()
    if not asset:
        raise HTTPException(status_code=404, detail="Asset not found")
    # Office scan: ถ้า auditor ยืนยัน/แก้แผนกมา ให้เทียบกับแผนกใน master —
    # ต่างกันแปลว่าของถูกย้ายแผนกจริง หรือ master ผิด ต้อง flag ให้ HQ ตรวจ
    dept_mismatch = False
    if req.scanned_department is not None:
        master_dept = (asset["department"] or "").strip()
        scanned_dept = (req.scanned_department or "").strip()
        if master_dept and scanned_dept and master_dept != scanned_dept:
            dept_mismatch = True
    # เช็คซ้ำข้าม session ในวันเดียวกัน branch เดียวกัน
    # ดึง scanned_by (ชื่อคนสแกน) + scanned_at ออกมาด้วย เพื่อส่งกลับให้ client
    # ตาม contract ใน API.md ({"error":"already_scanned","scanned_by":...,"scanned_at":...})
    # เดิมส่งแค่ detail เป็น string ธรรมดา ทำให้ฝั่ง index.html เช็ค data.error ไม่เจอ
    # และไม่ rollback การ์ดที่ขึ้น "Verified" แบบ optimistic ไปก่อนหน้า กลายเป็นบั๊ก
    # "สแกนซ้ำแล้วยังขึ้น Verified" ที่หน้างานเจอ
    cur.execute("""
        SELECT sl.id, sl.scanned_at, u.full_name AS scanned_by_name
        FROM scan_logs sl
        JOIN audit_sessions s ON s.id = sl.session_id
        LEFT JOIN users u ON u.id = sl.scanned_by
        WHERE sl.asset_id = %s
          AND s.branch_id = (SELECT branch_id FROM audit_sessions WHERE id = %s)
          AND s.audit_date = (SELECT audit_date FROM audit_sessions WHERE id = %s)
    """, (asset["id"], req.session_id, req.session_id))
    dup = cur.fetchone()
    if dup:
        raise HTTPException(status_code=409, detail={
            "error": "already_scanned",
            "scanned_by": dup["scanned_by_name"] or "unknown",
            "scanned_at": str(dup["scanned_at"])
        })
    # เช็คซ้ำเฉพาะ session นี้ (กรณี edge case ที่ query ข้างบนพลาด เช่น audit_date ไม่ตรงกันแบบไม่คาดคิด)
    cur.execute("""
        SELECT sl.id, sl.scanned_at, u.full_name AS scanned_by_name
        FROM scan_logs sl
        LEFT JOIN users u ON u.id = sl.scanned_by
        WHERE sl.session_id = %s AND sl.asset_id = %s
    """, (req.session_id, asset["id"]))
    dup2 = cur.fetchone()
    if dup2:
        raise HTTPException(status_code=409, detail={
            "error": "already_scanned",
            "scanned_by": dup2["scanned_by_name"] or "unknown",
            "scanned_at": str(dup2["scanned_at"])
        })
    cur.execute("""
        INSERT INTO scan_logs
            (session_id, asset_id, scanned_by, serial_found, serial_match, condition, remark, photo_url,
             scanned_department, dept_mismatch, dept_note, assigned_employee_id, assigned_employee_name)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
    """, (req.session_id, asset["id"], user["user_id"], req.serial_found,
          req.serial_match, req.condition, req.remark, req.photo_url,
          req.scanned_department, dept_mismatch, req.dept_note,
          req.assigned_employee_id, req.assigned_employee_name))
    scan_id = cur.fetchone()["id"]
    cur.execute("UPDATE audit_sessions SET status = 'on_process' WHERE id = %s AND status = 'open'", (req.session_id,))
    db.commit()
    return {"scan_id": scan_id, "asset_id": asset["id"]}

@app.get("/sessions/{session_id}/scans")
def get_scans(session_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("""
        SELECT sl.id, sl.scanned_at, sl.serial_match, sl.condition, sl.remark, sl.photo_url,
               sl.scanned_department, sl.dept_mismatch, sl.dept_note,
               sl.assigned_employee_id, sl.assigned_employee_name,
               sl.scanned_qty, sl.qty_confirmed, sl.auto_from_scan_id, a.qty AS master_qty,
               a.qr_key, a.name, a.serial_no, a.department AS master_department
        FROM scan_logs sl
        JOIN assets a ON a.id = sl.asset_id
        WHERE sl.session_id = %s
        ORDER BY sl.scanned_at DESC
    """, (session_id,))
    return {"scans": [dict(r) for r in cur.fetchall()]}

@app.get("/sessions/{session_id}/unmatched")
def get_session_unmatched(session_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    """รายการ unmatched (ไม่พบใน Master / ไม่มี QR 'NOQR-…') ของสาขา+วันตรวจเดียวกับ session นี้
    (รวมทุก session ของสาขานั้นในวันเดียวกัน — เพราะ login หลังปิดงานจะสร้าง session ใหม่ แต่รายการเดิมต้องไม่หาย)
    ไม่รวมที่ HQ reject แล้ว และไม่รวมที่จริงๆ มีใน Master"""
    cur = db.cursor()
    cur.execute("SELECT branch_id, audit_date FROM audit_sessions WHERE id = %s", (session_id,))
    s = cur.fetchone()
    if not s:
        raise HTTPException(status_code=404, detail="Session not found")
    cur.execute("""
        SELECT ua.id, ua.scanned_qr, ua.name_guess, ua.serial_no, ua.remark, ua.photo_url, ua.status, ua.scanned_at
        FROM unmatched_assets ua
        JOIN audit_sessions s2 ON s2.id = ua.session_id
        WHERE s2.branch_id = %s AND s2.audit_date = %s AND ua.status != 'rejected'
          AND NOT EXISTS (SELECT 1 FROM assets am WHERE am.qr_key = ua.scanned_qr AND COALESCE(am.is_active, true) = true)
        ORDER BY ua.scanned_at DESC
    """, (s["branch_id"], s["audit_date"]))
    return {"items": [dict(r) for r in cur.fetchall()]}

# ════════════════════════════════════════════════════════════════
# UNMATCHED ASSETS
# unmatched_assets columns: id, session_id, scanned_qr, serial_no,
#   name_guess, photo_url, scanned_by, branch_id, scanned_at,
#   status, hq_note, reviewed_at, matched_asset_code,
#   reviewed_by, updated_at
# ════════════════════════════════════════════════════════════════
@app.post("/unmatched")
def create_unmatched(req: UnmatchedCreate, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    # FIX (2026-09-07): กัน unmatched แถวซ้ำ — ต่างจาก POST /scans ที่มี guard 409 already_scanned
    # endpoint นี้ไม่เคยเช็คซ้ำเลย ทำให้เครื่อง Urovo ที่ยิงโค้ดรัวๆ / queue retry ของ frontend
    # (reliableSend → flushPendingQueue) / การกดปุ่ม SEND TO HQ ซ้ำ สร้าง unmatched_assets ได้
    # หลายแถวจากการสแกนจริงครั้งเดียว (เจอจริง session 98 — 3 แถว scanned_at ห่างกัน 0.6 วิ)
    # ถ้ามีแถว pending ที่ scanned_qr + session_id เดียวกันอยู่แล้ว ให้คืนแถวเดิมแทนการ insert ใหม่
    cur.execute("""
        SELECT id FROM unmatched_assets
        WHERE session_id = %s AND scanned_qr = %s AND status = 'pending'
        LIMIT 1
    """, (req.session_id, req.scanned_qr))
    existing = cur.fetchone()
    if existing:
        return {"unmatched_id": existing["id"], "deduped": True}
    # FIX: req.remark เดิมถูกรับเข้ามาใน UnmatchedCreate ถูกต้อง แต่ไม่เคยถูกใส่ลง INSERT จริง
    # ทำให้ remark ที่ auditor พิมพ์ตอนสแกนไม่เจอ (บางคนใช้ช่องนี้จด Serial No.) หายไปเงียบๆ ทุกครั้ง
    # ไม่ถึง HQ เลย — เจอจริงจากรายงานผู้ใช้ 2026-08-20 เพิ่มคอลัมน์ remark แยกจาก hq_note
    # (hq_note ไว้ให้ HQ เขียนทีหลังตอน review เท่านั้น ตาม pattern เดียวกับ scan_logs.note/hq_note)
    cur.execute("""
        INSERT INTO unmatched_assets
            (session_id, scanned_qr, serial_no, name_guess, photo_url, remark, scanned_by, branch_id,
             department_guess, assigned_employee_id, assigned_employee_name)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s) RETURNING id
    """, (req.session_id, req.scanned_qr, req.serial_no, req.name_guess,
          req.photo_url, req.remark, user["user_id"], user["branch_id"], req.department_guess,
          req.assigned_employee_id, req.assigned_employee_name))
    uid = cur.fetchone()["id"]
    db.commit()
    return {"unmatched_id": uid}

@app.get("/unmatched/pending")
def pending_unmatched(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("""
        SELECT ua.*, u.email as auditor FROM unmatched_assets ua
        LEFT JOIN users u ON u.id = ua.scanned_by
        WHERE ua.status = 'pending' ORDER BY ua.scanned_at DESC
    """)
    return {"items": [dict(r) for r in cur.fetchall()]}

# ════════════════════════════════════════════════════════════════
# DASHBOARD — คำนวณจาก scan_logs จริง ไม่ใช้ v_session_progress
# ════════════════════════════════════════════════════════════════
@app.get("/dashboard/summary")
def dashboard_summary(db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("""
        SELECT
            s.id          AS session_id,
            s.branch_id,
            s.name,
            s.status,
            s.audit_date,
            s.created_at,
            s.closed_at,
            s.started_by,
            COUNT(sl.id)  AS scanned_count,
            (SELECT COUNT(*) FROM assets a
             WHERE a.location_code = s.branch_id
               AND a.status = 'active') AS total_assets,
            (SELECT COUNT(*) FROM unmatched_assets ua
             WHERE ua.session_id = s.id
               AND ua.status = 'pending') AS unmatched_count
        FROM audit_sessions s
        LEFT JOIN scan_logs sl ON sl.session_id = s.id
        GROUP BY s.id, s.branch_id, s.name, s.status,
                 s.audit_date, s.created_at, s.closed_at, s.started_by
        ORDER BY s.audit_date DESC
    """)
    sessions_data = [dict(r) for r in cur.fetchall()]

    # Fallback: ถ้า total_assets = 0 ให้ใช้จำนวน distinct asset ที่ scan ไปแล้ว
    for s in sessions_data:
        if not s["total_assets"]:
            cur.execute("""
                SELECT COUNT(DISTINCT asset_id) AS cnt FROM scan_logs WHERE session_id = %s
            """, (s["session_id"],))
            s["total_assets"] = cur.fetchone()["cnt"] or 0

    cur.execute("SELECT COUNT(*) as total FROM assets WHERE status='active'")
    total_assets = cur.fetchone()["total"]
    cur.execute("SELECT COUNT(*) as total FROM unmatched_assets WHERE status='pending'")
    pending_unmatched = cur.fetchone()["total"]

    return {
        "total_assets": total_assets,
        "pending_unmatched": pending_unmatched,
        "sessions": sessions_data
    }

# ════════════════════════════════════════════════════════════════
# HQ ENDPOINTS
# ════════════════════════════════════════════════════════════════
@app.get("/hq/scans")
def hq_get_scans(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("""
        SELECT sl.id, sl.condition, sl.serial_found, sl.serial_match, sl.photo_url,
               sl.scanned_at, sl.hq_note, sl.scanned_department, sl.dept_mismatch, sl.dept_note,
               sl.assigned_employee_id, sl.assigned_employee_name,
               sl.scanned_qty, sl.qty_confirmed, sl.auto_from_scan_id, a.qty AS master_qty,
               a.asset_code, a.seq, a.qr_key,
               a.name AS asset_name, a.serial_no AS serial_master, a.department AS master_department,
               u.email AS auditor,
               s.id AS session_id, b.id AS branch_id, b.name AS branch_name
        FROM scan_logs sl
        LEFT JOIN assets a ON a.id = sl.asset_id
        LEFT JOIN users u ON u.id = sl.scanned_by
        LEFT JOIN audit_sessions s ON s.id = sl.session_id
        LEFT JOIN branches b ON b.id = s.branch_id
        ORDER BY sl.scanned_at DESC
    """)
    return {"scans": [dict(r) for r in cur.fetchall()]}

@app.patch("/hq/scans/{scan_id}")
def hq_update_scan(scan_id: int, req: ScanLogUpdate, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    fields, values = [], []
    if req.condition is not None:
        fields.append("condition = %s"); values.append(req.condition)
    if req.serial_found is not None:
        fields.append("serial_found = %s"); values.append(req.serial_found or None)
    if req.hq_note is not None:
        fields.append("hq_note = %s"); values.append(req.hq_note or None)
    if req.scanned_department is not None:
        fields.append("scanned_department = %s"); values.append(req.scanned_department)
    if req.dept_mismatch is not None:
        fields.append("dept_mismatch = %s"); values.append(req.dept_mismatch)
    if req.assigned_employee_id is not None:
        fields.append("assigned_employee_id = %s"); values.append(req.assigned_employee_id)
    if req.assigned_employee_name is not None:
        fields.append("assigned_employee_name = %s"); values.append(req.assigned_employee_name)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    fields.append("updated_at = NOW()")
    values.append(scan_id)
    cur.execute(f"UPDATE scan_logs SET {', '.join(fields)} WHERE id = %s RETURNING id", values)
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Scan log not found")
    db.commit()
    return {"ok": True, "scan_id": scan_id}

@app.delete("/hq/scans/{scan_id}")
def hq_delete_scan(scan_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    # ต้อง SELECT ข้อมูลก่อนลบเสมอ เพื่อเอาไปบันทึกใน scan_delete_logs
    # (ลบจริงแบบถาวร แต่เก็บ log แยกไว้ต่างหากตามที่ HQ ต้องการ audit trail)
    cur.execute("""
        SELECT sl.id, sl.session_id, a.id AS asset_id, a.asset_code, a.name, a.qr_key,
               s.branch_id
        FROM scan_logs sl
        JOIN assets a ON a.id = sl.asset_id
        LEFT JOIN audit_sessions s ON s.id = sl.session_id
        WHERE sl.id = %s
    """, (scan_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Scan not found")
    _record_scan_delete(cur, dict(row), row["session_id"], row["branch_id"], user, source="hq")
    _delete_auto_children(cur, scan_id, row["branch_id"], user, source="hq")   # แถวที่ตัดอัตโนมัติจาก scan นี้ลบตาม
    cur.execute("DELETE FROM scan_logs WHERE id = %s", (scan_id,))
    db.commit()
    return {"ok": True}

# ════════════════════════════════════════════════════════════════
# BRANCH SELF-SERVICE SCAN DELETE (แก้บั๊ก "ลบในแอพสแกนแล้วข้อมูลไม่หาย")
# ต่างจาก /hq/scans/{id} ตรงที่ผูกด้วย session_id + qr_key แทน scan_id
# เพราะฝั่งแอพสแกน (index.html) เก็บ log ในเครื่องด้วย qr_key ไม่รู้จัก scan_id ของ DB
# อนุญาตให้สาขาลบได้เฉพาะ session ของสาขาตัวเอง และต้องยังไม่ปิดงาน (status != 'done')
# ถ้าปิดงานแล้วต้องให้ HQ ลบผ่าน /hq/scans/{id} แทน เพื่อให้มี oversight
# ════════════════════════════════════════════════════════════════
@app.delete("/scans")
def delete_scan_by_qr(session_id: int, qr_key: str, db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("SELECT id, branch_id, status FROM audit_sessions WHERE id = %s", (session_id,))
    sess = cur.fetchone()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if user["role"] != "hq_admin" and sess["branch_id"] != user.get("branch_id"):
        raise HTTPException(status_code=403, detail="ไม่มีสิทธิ์ลบ scan ของสาขาอื่น")
    if sess["status"] == "done" and user["role"] != "hq_admin":
        raise HTTPException(status_code=400, detail={
            "error": "session_closed",
            "message": "Session นี้ปิดงานแล้ว ลบจากหน้าแอพสแกนไม่ได้ กรุณาแจ้ง HQ ให้ลบให้"
        })
    cur.execute("""
        SELECT sl.id, sl.session_id, a.id AS asset_id, a.asset_code, a.name, a.qr_key
        FROM scan_logs sl
        JOIN assets a ON a.id = sl.asset_id
        WHERE sl.session_id = %s AND a.qr_key = %s
    """, (session_id, qr_key))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="ไม่พบ scan ของ QR นี้ในรอบนี้ (อาจยังไม่ถูกบันทึกเข้าระบบ)")
    _record_scan_delete(cur, dict(row), session_id, sess["branch_id"], user, source="branch")
    child_keys = _delete_auto_children(cur, row["id"], sess["branch_id"], user, source="branch")   # แถวที่ตัดอัตโนมัติลบตาม
    cur.execute("DELETE FROM scan_logs WHERE id = %s", (row["id"],))
    db.commit()
    return {"ok": True, "deleted_scan_id": row["id"], "deleted_auto_keys": child_keys}

# ════════════════════════════════════════════════════════════════
# BRANCH SELF-SERVICE SCAN UPDATE (แก้บั๊ก "ถ่ายรูปแล้วอัพขึ้น Cloudinary สำเร็จ
# แต่ Dashboard ไม่มีรูป")
# สาเหตุจริง: index.html สร้าง scan_log ทันทีตอนสแกนเจอ QR (POST /scans ครั้งแรก,
# ยังไม่มีรูป) แล้วพอผู้ใช้ถ่ายรูป+กด SAVE จะยิง POST /scans อีกครั้งพร้อม photo_url
# ซึ่งชนกับ scan_log ที่มีอยู่แล้ว (asset เดิม, session เดิม) โดน guard "already_scanned"
# ตอบ 409 กลับไป แล้ว photo_url ก็หายไปเงียบๆ เพราะ frontend ปฏิบัติกับ 409 เป็น "สำเร็จ"
# (ดู reliableSend ใน index.html) ทางแก้: แยก endpoint นี้ไว้ "แก้ไข" record ที่มีอยู่แล้ว
# แทนที่จะพยายาม POST ซ้ำ — index.html เรียก endpoint นี้แทน saveScanLog() ตอนแนบรูป/remark
# ════════════════════════════════════════════════════════════════
@app.patch("/scans")
def update_scan_by_qr(session_id: int, qr_key: str, req: ScanLogPatchByQR,
                       db=Depends(get_db), user=Depends(get_current_user)):
    cur = db.cursor()
    cur.execute("SELECT id, branch_id, status FROM audit_sessions WHERE id = %s", (session_id,))
    sess = cur.fetchone()
    if not sess:
        raise HTTPException(status_code=404, detail="Session not found")
    if user["role"] != "hq_admin" and sess["branch_id"] != user.get("branch_id"):
        raise HTTPException(status_code=403, detail="ไม่มีสิทธิ์แก้ไข scan ของสาขาอื่น")
    if sess["status"] == "done" and user["role"] != "hq_admin":
        raise HTTPException(status_code=400, detail={
            "error": "session_closed",
            "message": "Session นี้ปิดงานแล้ว แก้ไขจากหน้าแอพสแกนไม่ได้ กรุณาแจ้ง HQ"
        })
    cur.execute("""
        SELECT sl.id, sl.asset_id, a.department AS master_department FROM scan_logs sl
        JOIN assets a ON a.id = sl.asset_id
        WHERE sl.session_id = %s AND a.qr_key = %s
    """, (session_id, qr_key))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="ไม่พบ scan ของ QR นี้ในรอบนี้ (อาจยังไม่ถูกบันทึกเข้าระบบ)")

    fields, values = [], []
    if req.photo_url is not None: fields.append("photo_url = %s"); values.append(req.photo_url)
    if req.remark is not None: fields.append("remark = %s"); values.append(req.remark)
    if req.serial_found is not None: fields.append("serial_found = %s"); values.append(req.serial_found)
    if req.serial_match is not None: fields.append("serial_match = %s"); values.append(req.serial_match)
    if req.condition is not None: fields.append("condition = %s"); values.append(req.condition)
    if req.scanned_department is not None:
        fields.append("scanned_department = %s"); values.append(req.scanned_department)
        master_dept = (row["master_department"] or "").strip()
        scanned_dept = (req.scanned_department or "").strip()
        mismatch = bool(master_dept and scanned_dept and master_dept != scanned_dept)
        fields.append("dept_mismatch = %s"); values.append(mismatch)
    if req.dept_note is not None: fields.append("dept_note = %s"); values.append(req.dept_note)
    if req.assigned_employee_id is not None: fields.append("assigned_employee_id = %s"); values.append(req.assigned_employee_id)
    if req.assigned_employee_name is not None: fields.append("assigned_employee_name = %s"); values.append(req.assigned_employee_name)
    if req.scanned_qty is not None:
        if req.scanned_qty < 1 or req.scanned_qty > 100000:
            raise HTTPException(status_code=400, detail="scanned_qty ต้องเป็นจำนวนเต็ม 1–100000")
        fields.append("scanned_qty = %s"); values.append(req.scanned_qty)
    if req.qty_confirmed is not None: fields.append("qty_confirmed = %s"); values.append(req.qty_confirmed)
    if not fields:
        raise HTTPException(status_code=400, detail="No fields to update")
    fields.append("updated_at = NOW()")
    values.append(row["id"])
    cur.execute(f"UPDATE scan_logs SET {', '.join(fields)} WHERE id = %s", values)
    cover = {"auto": [], "removed": [], "short": 0}
    if req.scanned_qty is not None:
        # ระบุจำนวน N>1 → ตัด Master แถวพี่น้องให้อีก N-1 แถว (ดู _auto_cover_sync)
        cover = _auto_cover_sync(cur, row["id"], session_id, row["asset_id"], req.scanned_qty, user)
    db.commit()
    return {"ok": True, "scan_id": row["id"], "auto": cover["auto"],
            "removed": cover["removed"], "short": cover["short"]}

@app.get("/hq/scan-delete-logs")
def hq_get_scan_delete_logs(branch_id: Optional[str] = None, session_id: Optional[int] = None,
                             db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    query = "SELECT * FROM scan_delete_logs WHERE 1=1"
    params = []
    if branch_id:
        query += " AND branch_id = %s"; params.append(branch_id)
    if session_id:
        query += " AND session_id = %s"; params.append(session_id)
    query += " ORDER BY deleted_at DESC LIMIT 200"
    cur.execute(query, tuple(params))
    return {"logs": [dict(r) for r in cur.fetchall()]}

@app.delete("/hq/scans/{scan_id}/photo", status_code=204)
async def hq_delete_scan_photo(scan_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("SELECT photo_url FROM scan_logs WHERE id = %s", (scan_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Scan not found")
    old_url = row["photo_url"]
    if old_url and "cloudinary.com" in old_url:
        try:
            cloud  = os.getenv("CLOUDINARY_CLOUD_NAME", "")
            key    = os.getenv("CLOUDINARY_API_KEY", "")
            secret = os.getenv("CLOUDINARY_API_SECRET", "")
            if cloud and key and secret:
                public_id = _cloudinary_public_id(old_url)
                if public_id:
                    ts  = int(time.time())
                    sig = _cloudinary_sign({"public_id": public_id, "timestamp": ts}, secret)
                    async with httpx.AsyncClient() as client:
                        await client.post(
                            f"https://api.cloudinary.com/v1_1/{cloud}/image/destroy",
                            data={"public_id": public_id, "timestamp": ts,
                                  "api_key": key, "signature": sig}, timeout=15)
        except Exception as e:
            print(f"[WARN] Cloudinary delete failed: {e}")
    cur.execute("UPDATE scan_logs SET photo_url = NULL, updated_at = NOW() WHERE id = %s", (scan_id,))
    db.commit()
    cur.close()

@app.post("/hq/scans/{scan_id}/photo")
async def hq_upload_scan_photo(scan_id: int, photo: UploadFile = File(...), db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if not photo.content_type.startswith("image/"):
        raise HTTPException(status_code=400, detail="รองรับเฉพาะไฟล์รูปภาพ")
    content = await photo.read()
    if len(content) > 5 * 1024 * 1024:
        raise HTTPException(status_code=400, detail="ไฟล์ใหญ่เกิน 5MB")
    cur = db.cursor()
    cur.execute("""
        SELECT b.id as branch_id FROM scan_logs sl
        LEFT JOIN audit_sessions s ON s.id = sl.session_id
        LEFT JOIN branches b ON b.id = s.branch_id
        WHERE sl.id = %s
    """, (scan_id,))
    row = cur.fetchone()
    if not row:
        raise HTTPException(status_code=404, detail="Scan not found")
    branch_id = row["branch_id"] or "unknown"
    cloud  = os.getenv("CLOUDINARY_CLOUD_NAME", "")
    key    = os.getenv("CLOUDINARY_API_KEY", "")
    secret = os.getenv("CLOUDINARY_API_SECRET", "")
    if not (cloud and key and secret):
        raise HTTPException(status_code=500, detail="Cloudinary ยังไม่ได้ตั้งค่า ENV")
    ts        = int(time.time())
    public_id = f"bata-audit/{branch_id}/scan_{scan_id}_{ts}"
    sig       = _cloudinary_sign({"public_id": public_id, "timestamp": ts}, secret)
    async with httpx.AsyncClient() as client:
        resp = await client.post(
            f"https://api.cloudinary.com/v1_1/{cloud}/image/upload",
            data={"api_key": key, "timestamp": ts, "signature": sig, "public_id": public_id},
            files={"file": (photo.filename, content, photo.content_type)}, timeout=30)
    if resp.status_code != 200:
        raise HTTPException(status_code=500, detail=f"Upload ไม่สำเร็จ: {resp.text[:200]}")
    photo_url = resp.json().get("secure_url", "")
    if not photo_url:
        raise HTTPException(status_code=500, detail="ไม่ได้รับ URL จาก Cloudinary")
    cur.execute("UPDATE scan_logs SET photo_url = %s, updated_at = NOW() WHERE id = %s", (photo_url, scan_id))
    db.commit()
    cur.close()
    return {"photo_url": photo_url}

@app.patch("/hq/unmatched/{unmatched_id}")
def hq_update_unmatched(unmatched_id: int, req: UnmatchedUpdate, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if req.status not in ("matched", "rejected"):
        raise HTTPException(status_code=400, detail="status must be 'matched' or 'rejected'")
    cur = db.cursor()
    cur.execute("""
        SELECT ua.*, u.full_name as auditor_name FROM unmatched_assets ua
        LEFT JOIN users u ON u.id = ua.scanned_by
        WHERE ua.id = %s
    """, (unmatched_id,))
    um = cur.fetchone()
    if not um:
        raise HTTPException(status_code=404, detail="Unmatched asset not found")
    hq_note = req.hq_note or f"{'Matched' if req.status == 'matched' else 'Rejected'} by HQ - {user['employee_id']}"
    cur.execute("""
        UPDATE unmatched_assets
        SET status=%s, hq_note=%s, matched_asset_code=%s,
            serial_no=COALESCE(%s,serial_no), reviewed_by=%s,
            reviewed_at=NOW(), updated_at=NOW()
        WHERE id=%s
    """, (req.status, hq_note, req.matched_asset_code, req.serial_no, user["user_id"], unmatched_id))
    if req.status == "matched" and req.matched_asset_code:
        cur.execute("SELECT id FROM assets WHERE asset_code = %s LIMIT 1", (req.matched_asset_code,))
        asset = cur.fetchone()
        if asset:
            cur.execute("""
                INSERT INTO scan_logs
                    (session_id, asset_id, scanned_by, serial_found, serial_match,
                     condition, remark, photo_url, hq_note, scanned_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
                ON CONFLICT DO NOTHING
            """, (um["session_id"], asset["id"], um["scanned_by"],
                  req.serial_no or um.get("serial_no"), None, "good",
                  f"[Matched from Unmatched] QR: {um['scanned_qr']}",
                  um.get("photo_url"), hq_note,
                  um.get("scanned_at") or datetime.now()))
    db.commit()
    return {"ok": True, "unmatched_id": unmatched_id, "status": req.status}

@app.get("/hq/unmatched")
def hq_get_unmatched(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    # FIX (2026-09-07): ติดธง exists_in_master / already_verified ให้ HQ เห็นทันทีว่า unmatched
    # แถวไหนจริงๆ มี qr_key ตรงกับ asset ใน master แล้ว (มักเกิดจากตอนสแกน /assets/lookup ล่ม
    # ชั่วคราว frontend เลย fallback ไป "log เป็น unmatched" ทั้งที่ของมีอยู่จริง — เจอจริง
    # FUR012013060005SEQ028 ที่ถูก verify สำเร็จอีก 20 นาทีต่อมาแต่แถว unmatched ยังค้าง pending)
    # ให้ Dashboard ขึ้น badge + ให้ HQ กด reject ได้เร็ว ไม่ต้องไล่เช็คทีละแถวเอง
    cur.execute("""
        SELECT ua.id, ua.scanned_qr, ua.name_guess, ua.serial_no, ua.photo_url, ua.remark,
               ua.scanned_at, ua.status, ua.hq_note, ua.matched_asset_code, ua.department_guess,
               ua.assigned_employee_id, ua.assigned_employee_name,
               u.email AS auditor, COALESCE(b.id, s.branch_id, ua.branch_id) AS branch_id, b.name AS branch_name,
               (am.id IS NOT NULL) AS exists_in_master,
               am.name AS master_name,
               (am.id IS NOT NULL AND EXISTS (
                   SELECT 1 FROM scan_logs sl WHERE sl.asset_id = am.id
               )) AS already_verified
        FROM unmatched_assets ua
        LEFT JOIN users u ON u.id = ua.scanned_by
        LEFT JOIN audit_sessions s ON s.id = ua.session_id
        LEFT JOIN branches b ON b.id = s.branch_id
        LEFT JOIN assets am ON am.qr_key = ua.scanned_qr AND COALESCE(am.is_active, true) = true
        ORDER BY ua.scanned_at DESC
    """)
    return {"items": [dict(r) for r in cur.fetchall()]}

@app.get("/hq/assets")
def hq_get_all_assets(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    # DISTINCT ON (a.id) ที่นี่สำคัญมาก: scan_logs มี unique constraint แค่ (session_id, asset_id)
    # ไม่ใช่ (asset_id) เดี่ยวๆ ดังนั้น asset ที่ถูกตรวจนับซ้ำหลายรอบ (audit session คนละวัน) จะมี
    # scan_logs หลายแถว ถ้า JOIN ตรงๆ แบบเดิมจะได้ asset แถวเดียวกันซ้ำ 1 ครั้งต่อ 1 scan_log
    # (เจอจริงใน production 2026-08-17 — ของที่สแกนคนละวันโผล่ซ้ำในหน้า Overview) ใช้ DISTINCT ON
    # เลือกมาแค่ scan ล่าสุด (scanned_at DESC) ต่อ asset 1 ชิ้น ให้เหลือ 1 แถวต่อ asset เสมอ
    cur.execute("""
        SELECT * FROM (
            SELECT DISTINCT ON (a.id)
                   a.id, a.qr_key, a.asset_code, a.seq, a.name, a.serial_no,
                   a.location_code, a.location_override, a.department, a.purchase_date, a.status, a.qty,
                   CASE WHEN sl.id IS NOT NULL THEN true ELSE false END AS is_scanned,
                   sl.scanned_at, sl.scanned_qty, sl.qty_confirmed, sl.auto_from_scan_id,
                   (SELECT count(*) FROM scan_logs c WHERE c.auto_from_scan_id = sl.id) AS auto_count,
                   u.email AS scanned_by, s.branch_id
            FROM assets a
            LEFT JOIN scan_logs sl ON sl.asset_id = a.id
            LEFT JOIN users u ON u.id = sl.scanned_by
            LEFT JOIN audit_sessions s ON s.id = sl.session_id
            WHERE a.status = 'active' AND COALESCE(a.is_active, true) = true
            ORDER BY a.id, sl.scanned_at DESC NULLS LAST
        ) t
        ORDER BY t.location_code, t.asset_code, t.seq
    """)
    assets = [dict(r) for r in cur.fetchall()]
    total   = len(assets)
    scanned = sum(1 for a in assets if a["is_scanned"])
    return {"total": total, "scanned": scanned, "pending": total - scanned, "assets": assets}

class AssetCreate(BaseModel):
    asset_code: str
    seq: str = "000"
    location_code: str
    location_name: Optional[str] = None
    name: str
    serial_no: Optional[str] = None
    qty: int = 1
    purchase_date: Optional[date] = None
    department: Optional[str] = None

@app.post("/hq/assets")
def hq_create_asset(req: AssetCreate, db=Depends(get_db), user=Depends(get_current_user)):
    """เพิ่ม asset ทีละรายการจาก Dashboard — คีย์ (asset_code, seq), qr_key = code+'SEQ'+seq ตามสติกเกอร์
    ของที่มีอยู่แล้วไม่ถูกเขียนทับ (409) ยกเว้นแถวที่เคย Undo (is_active=false) จะถูกเปิดใช้ใหม่"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    code = req.asset_code.strip().upper()
    seq = req.seq.strip().upper()
    if seq.startswith("SEQ"):
        seq = seq[3:]
    loc = req.location_code.strip()
    name = req.name.strip()
    if not code or len(code) > 40 or not code.isalnum() or "SEQ" in code:
        raise HTTPException(status_code=400, detail="รหัสสินทรัพย์ไม่ถูกต้อง (ไม่ต้องใส่ SEQ ในช่องรหัส)")
    if not seq.isdigit() or len(seq) > 4:
        raise HTTPException(status_code=400, detail="ลำดับ (SEQ) ต้องเป็นตัวเลขไม่เกิน 4 หลัก")
    seq = seq.zfill(3)
    if not loc or len(loc) > 20 or not loc.isalnum():
        raise HTTPException(status_code=400, detail="รหัสสาขาไม่ถูกต้อง")
    if not name:
        raise HTTPException(status_code=400, detail="กรุณาใส่ชื่อสินทรัพย์")
    if req.qty < 1 or req.qty > 100000:
        raise HTTPException(status_code=400, detail="จำนวนต้องอยู่ระหว่าง 1–100000")

    cur = db.cursor()
    cur.execute("SELECT location_name FROM assets WHERE location_code = %s AND location_name IS NOT NULL LIMIT 1", (loc,))
    found = cur.fetchone()
    loc_name = (found["location_name"] if found else None) or (req.location_name or "").strip() or loc
    batch_id = uuid.uuid4().hex
    try:
        cur.execute("INSERT INTO branches (id, name) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING", (loc, loc_name))
        cur.execute("""
            INSERT INTO assets (asset_code, seq, qr_key, location_code, location_name, name, status, serial_no,
                                purchase_date, qty, department, import_batch_id, is_active, imported_at)
            VALUES (%s,%s,%s,%s,%s,%s,'active',%s,%s,%s,%s,%s,true,NOW())
            ON CONFLICT (asset_code, seq) DO UPDATE SET
                qr_key = EXCLUDED.qr_key, location_code = EXCLUDED.location_code,
                location_name = EXCLUDED.location_name, name = EXCLUDED.name, status = 'active',
                serial_no = EXCLUDED.serial_no, purchase_date = EXCLUDED.purchase_date, qty = EXCLUDED.qty,
                department = EXCLUDED.department, import_batch_id = EXCLUDED.import_batch_id,
                is_active = true, imported_at = NOW()
            WHERE assets.is_active = false
            RETURNING id
        """, (code, seq, f"{code}SEQ{seq}", loc, loc_name, name, (req.serial_no or "").strip() or None,
              req.purchase_date, req.qty, (req.department or "").strip() or None, batch_id))
        row = cur.fetchone()
        if not row:
            db.rollback()
            raise HTTPException(status_code=409, detail=f"{code} SEQ{seq} มีในทะเบียนแล้ว (อาจถูก Write off ไปแล้ว)")
        # เก็บร่องรอยว่าใครเพิ่ม เมื่อไร
        cur.execute("""
            INSERT INTO import_batches (batch_id, file_name, row_count, imported_by, status)
            VALUES (%s,%s,1,%s,'active')
        """, (batch_id, f"Add Asset {code}SEQ{seq}", user["employee_id"]))
        db.commit()
    except HTTPException:
        raise
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"เพิ่ม Asset ไม่สำเร็จ: {e}")
    return {"ok": True, "asset_id": row["id"], "qr_key": f"{code}SEQ{seq}"}

@app.patch("/hq/assets/{asset_id}/location")
def hq_update_asset_location(asset_id: int, req: AssetLocationUpdate, db=Depends(get_db), user=Depends(get_current_user)):
    """HQ ย้าย location ของ asset (assets.location_code) + ตั้ง location_override=true
    ให้ Dashboard จัดกลุ่มตามค่านี้ แทนสาขาของ session ที่สแกน (ดู migration_asset_location_override.sql)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    code = (req.location_code or "").strip()
    if not code or len(code) > 20 or not code.isalnum():
        raise HTTPException(status_code=400, detail="Invalid location_code")
    cur = db.cursor()
    cur.execute("""
        UPDATE assets SET location_code = %s, location_override = true
         WHERE id = %s AND COALESCE(is_active, true) = true
     RETURNING id, asset_code, seq, location_code
    """, (code, asset_id))
    row = cur.fetchone()
    if not row:
        db.rollback()
        raise HTTPException(status_code=404, detail="Asset not found")
    db.commit()
    return {"ok": True, "asset_id": row["id"], "location_code": row["location_code"]}

@app.post("/hq/assets/{asset_id}/write-off")
def hq_write_off_asset(asset_id: int, req: AssetWriteOff, db=Depends(get_db), user=Depends(get_current_user)):
    """Write off (ตัดออกจากทะเบียน) ที่ตัว asset master — ไม่ต้องมี scan/session
    ตั้ง assets.status = 'disposed' ทำให้ asset หลุดจาก /hq/assets (กรอง status = 'active')
    ข้อมูลเดิมไม่ถูกลบ เก็บเหตุผล/ผู้ทำ/เวลาไว้ในคอลัมน์ write_off_* (ดู migration_asset_writeoff.sql)"""
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if req.reason not in WRITE_OFF_REASONS:
        raise HTTPException(status_code=400, detail="Invalid write-off reason")
    remark = (req.remark or "").strip()
    if req.reason == "other" and not remark:
        raise HTTPException(status_code=400, detail="Remark is required when reason is 'other'")
    cur = db.cursor()
    cur.execute("""
        UPDATE assets
           SET status = 'disposed',
               write_off_reason = %s,
               write_off_remark = %s,
               written_off_by = %s,
               written_off_at = NOW()
         WHERE id = %s AND status = 'active' AND COALESCE(is_active, true) = true
     RETURNING id, asset_code, seq
    """, (req.reason, remark or None, user["employee_id"], asset_id))
    row = cur.fetchone()
    if not row:
        db.rollback()
        raise HTTPException(status_code=404, detail="Asset not found or already written off")
    db.commit()
    return {"ok": True, "asset_id": row["id"], "asset_code": row["asset_code"], "seq": row["seq"]}

@app.delete("/hq/sessions/{session_id}")
def hq_delete_session(session_id: int, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("DELETE FROM scan_logs WHERE session_id = %s", (session_id,))
    cur.execute("DELETE FROM unmatched_assets WHERE session_id = %s", (session_id,))
    cur.execute("DELETE FROM audit_sessions WHERE id = %s RETURNING id", (session_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail="Session not found")
    db.commit()
    return {"ok": True, "session_id": session_id}

@app.post("/hq/sessions/merge")
def hq_merge_sessions(req: MergeSessionsRequest, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if not req.merge_session_ids:
        raise HTTPException(status_code=400, detail="ไม่มี session ที่ต้อง merge")
    cur = db.cursor()
    cur.execute("SELECT id FROM audit_sessions WHERE id = %s", (req.primary_session_id,))
    if not cur.fetchone():
        raise HTTPException(status_code=404, detail=f"Primary session #{req.primary_session_id} ไม่พบ")
    moved_scans = moved_unmatched = deleted_sessions = 0
    for sid in req.merge_session_ids:
        if sid == req.primary_session_id:
            continue
        cur.execute("""
            UPDATE scan_logs SET session_id=%s
            WHERE session_id=%s
              AND asset_id NOT IN (SELECT asset_id FROM scan_logs WHERE session_id=%s)
        """, (req.primary_session_id, sid, req.primary_session_id))
        moved_scans += cur.rowcount
        cur.execute("DELETE FROM scan_logs WHERE session_id = %s", (sid,))
        cur.execute("UPDATE unmatched_assets SET session_id=%s WHERE session_id=%s", (req.primary_session_id, sid))
        moved_unmatched += cur.rowcount
        cur.execute("DELETE FROM audit_sessions WHERE id = %s", (sid,))
        deleted_sessions += cur.rowcount
    cur.execute("""
        UPDATE audit_sessions SET status='on_process'
        WHERE id=%s AND status='open'
          AND EXISTS (SELECT 1 FROM scan_logs WHERE session_id=%s)
    """, (req.primary_session_id, req.primary_session_id))
    db.commit()
    cur.close()
    return {"ok": True, "primary_session_id": req.primary_session_id,
            "deleted_sessions": deleted_sessions, "moved_scans": moved_scans,
            "moved_unmatched": moved_unmatched}

# ════════════════════════════════════════════════════════════════
# ASSET IMPORT (HQ only)
# ════════════════════════════════════════════════════════════════
EXPECTED_COLUMNS = [
    "รหัสสินทรัพย์", "ลำดับ", "รหัสที่ตั้ง", "ชื่อที่ตั้ง",
    "รายละเอียดสินทรัพย์(อังกฤษ)", "สถานะสินทรัพย์", "เลขที่เครื่อง",
    "วันที่ซื้อ", "จำนวน", "มูลค่าสินทรัพย์", "คสส.", "มูลค่าทางบัญชี",
]

# รหัสสถานะในไฟล์ Excel ของ HQ ('A' = active เป็นต้น) -> ค่า status เต็มที่ระบบใช้กรองอยู่จริง (WHERE status='active')
# ถ้าเจอรหัสใหม่ที่ไม่อยู่ใน map นี้ ให้เพิ่มเข้ามาแทนที่จะปล่อยรหัสดิบเข้า DB ตรงๆ (จะทำให้ asset หายจากทุกหน้าที่กรอง status='active')
_STATUS_CODE_MAP = {
    "A": "active",
    "D": "disposed",
    "T": "transferred",
    "M": "missing",
}

def _parse_thai_date_string(value):
    """แปลง string วันที่ที่มาจากไฟล์ Excel (เก็บเป็น text ไม่ใช่ date serial) ให้เป็น ISO YYYY-MM-DD
    รองรับรูปแบบที่เจอจริง: 26/06/2026 (DD/MM/YYYY ค.ศ.), 26/06/2569 (DD/MM/YYYY พ.ศ.)
    คืนค่า (parsed_date_or_None, ok:bool) — ok=False หมายถึง parse ไม่ได้ ต้องเตือนแอดมิน ไม่ใช่ปล่อยเป็น NULL เงียบๆ"""
    if not value:
        return None, True  # ไม่มีค่าเลยถือว่าโอเค ไม่ใช่ error การ parse
    s = str(value).strip()
    if not s:
        return None, True
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%Y-%m-%d"):
        try:
            dt = datetime.strptime(s, fmt)
            year = dt.year
            if year > 2400:  # พ.ศ. -> ค.ศ.
                year -= 543
            return f"{year:04d}-{dt.month:02d}-{dt.day:02d}", True
        except ValueError:
            continue
    # รูปแบบไม่ตรง pattern ใดเลย — ส่งกลับ None พร้อม ok=False เพื่อให้ฝั่ง preview แสดง warning แทนที่จะเงียบ
    return None, False


def _parse_asset_excel(content: bytes, filename: str):
    """อ่านไฟล์ .xls/.xlsx แล้วคืน list of dict ที่ map เป็นชื่อ column ของ DB แล้ว"""
    rows_out = []

    def _row_to_dict(values):
        if not values or not str(values[0]).strip():
            return None
        if str(values[0]).strip().lower() in ("grand total", "รหัสสินทรัพย์"):
            return None
        try:
            asset_code = str(values[0]).strip()
            seq        = str(values[1]).strip() if values[1] not in (None, "") else ""
            location_code = str(values[2]).strip() if len(values) > 2 else ""
            location_name = str(values[3]).strip() if len(values) > 3 else ""
            name          = str(values[4]).strip() if len(values) > 4 else ""
            status_code   = str(values[5]).strip() if len(values) > 5 else "A"
            status        = _STATUS_CODE_MAP.get(status_code.upper(), "active")
            status_known  = status_code.upper() in _STATUS_CODE_MAP
            serial_no     = str(values[6]).strip() if len(values) > 6 and values[6] else None
            purchase_date_raw = values[7] if len(values) > 7 else None
            qty            = float(values[8]) if len(values) > 8 and values[8] not in (None, "") else 0
            purchase_price = float(values[9]) if len(values) > 9 and values[9] not in (None, "") else 0
            accumulated_dep = float(values[10]) if len(values) > 10 and values[10] not in (None, "") else 0
            net_book_value  = float(values[11]) if len(values) > 11 and values[11] not in (None, "") else 0
            # คอลัมน์แผนก (Office Scan) — เพิ่มต่อท้ายแบบ optional เพื่อไม่ทำลาย
            # compatibility กับไฟล์ Excel รุ่นเก่าที่ยังไม่มีคอลัมน์นี้ (จะเป็น None ไปก่อน)
            department = str(values[12]).strip() if len(values) > 12 and values[12] not in (None, "") else None
        except (ValueError, IndexError) as e:
            raise HTTPException(status_code=400, detail=f"แถวข้อมูลผิดรูปแบบ: {values} ({e})")
        if not asset_code:
            return None
        warnings = []
        if not status_known:
            warnings.append(f"ไม่รู้จักรหัสสถานะ '{status_code}' — ใช้ 'active' เป็นค่า default ไว้ก่อน กรุณาตรวจสอบ")
        return {
            "asset_code": asset_code, "seq": seq, "qr_key": asset_code + seq,
            "location_code": location_code, "location_name": location_name,
            "name": name, "status": status, "serial_no": serial_no,
            "purchase_date_raw": purchase_date_raw,
            "qty": qty, "purchase_price": purchase_price,
            "accumulated_dep": accumulated_dep, "net_book_value": net_book_value,
            "department": department,
            "warnings": warnings,
        }

    if filename.lower().endswith(".xls"):
        wb = xlrd.open_workbook(file_contents=content)
        sheet = wb.sheet_by_index(0)
        for r in range(1, sheet.nrows):
            values = sheet.row_values(r)
            d = _row_to_dict(values)
            if d:
                if isinstance(d["purchase_date_raw"], float):
                    y, m, day, *_ = xlrd.xldate_as_tuple(d["purchase_date_raw"], wb.datemode)
                    d["purchase_date"] = f"{y:04d}-{m:02d}-{day:02d}"
                else:
                    parsed, ok = _parse_thai_date_string(d["purchase_date_raw"])
                    d["purchase_date"] = parsed
                    if not ok:
                        d["warnings"].append(f"แปลงวันที่ '{d['purchase_date_raw']}' ไม่ได้ — purchase_date จะถูกบันทึกเป็นค่าว่าง")
                rows_out.append(d)
    elif filename.lower().endswith(".xlsx"):
        wb = openpyxl.load_workbook(io.BytesIO(content), data_only=True)
        sheet = wb.worksheets[0]
        for row in sheet.iter_rows(min_row=2, values_only=True):
            d = _row_to_dict(list(row))
            if d:
                pd = d["purchase_date_raw"]
                if hasattr(pd, "strftime"):
                    d["purchase_date"] = pd.strftime("%Y-%m-%d")
                else:
                    parsed, ok = _parse_thai_date_string(pd)
                    d["purchase_date"] = parsed
                    if not ok:
                        d["warnings"].append(f"แปลงวันที่ '{pd}' ไม่ได้ — purchase_date จะถูกบันทึกเป็นค่าว่าง")
                rows_out.append(d)
    else:
        raise HTTPException(status_code=400, detail="รองรับเฉพาะไฟล์ .xls หรือ .xlsx เท่านั้น")

    if not rows_out:
        raise HTTPException(status_code=400, detail="ไม่พบข้อมูลในไฟล์ (หรือไฟล์ว่างเปล่า)")
    return rows_out


IMPORT_FILE_SIZE_LIMIT = 10 * 1024 * 1024  # 10MB — asset list ไฟล์จริงมักไม่ใหญ่เกินนี้ ป้องกันอัปโหลดไฟล์ผิดประเภท

async def _read_upload_with_size_limit(file: UploadFile) -> bytes:
    content = await file.read()
    if len(content) > IMPORT_FILE_SIZE_LIMIT:
        raise HTTPException(status_code=400, detail=f"ไฟล์ใหญ่เกินไป ({len(content)/1024/1024:.1f}MB) — รองรับสูงสุด {IMPORT_FILE_SIZE_LIMIT//1024//1024}MB")
    return content


@app.post("/hq/assets/import/preview")
async def hq_import_assets_preview(file: UploadFile = File(...), user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    content = await _read_upload_with_size_limit(file)
    rows = _parse_asset_excel(content, file.filename)

    cur = db.cursor()
    codes = [(r["asset_code"], r["seq"]) for r in rows]
    if codes:
        # FIX: เดิมเช็ค duplicate จากทุกแถวไม่ว่า is_active หรือไม่ ทำให้ asset ที่เคยถูก
        # Undo import ไปแล้ว (is_active=false) ยังถูกฟ้องว่า "ซ้ำ" อยู่ตลอดไป ทั้งที่จริงๆ
        # ควร import ใหม่ได้ (ดูคอมเมนต์ยาวใน /hq/assets/import/confirm ด้านล่าง)
        cur.execute("SELECT asset_code, seq FROM assets WHERE (asset_code, seq) IN %s AND COALESCE(is_active, true) = true", (tuple(codes),))
        existing = {(r["asset_code"], r["seq"]) for r in cur.fetchall()}
    else:
        existing = set()

    preview = []
    for r in rows:
        is_dup = (r["asset_code"], r["seq"]) in existing
        preview.append({**{k: v for k, v in r.items() if k != "purchase_date_raw"}, "duplicate": is_dup})

    return {"file_name": file.filename, "total_rows": len(rows),
            "duplicate_count": sum(1 for p in preview if p["duplicate"]),
            "warning_count": sum(1 for p in preview if p["warnings"]),
            "rows": preview}


@app.post("/hq/assets/import/confirm")
async def hq_import_assets_confirm(file: UploadFile = File(...), user=Depends(get_current_user), db=Depends(get_db)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    content = await _read_upload_with_size_limit(file)
    rows = _parse_asset_excel(content, file.filename)

    batch_id = uuid.uuid4().hex
    cur = db.cursor()
    inserted = skipped = 0
    try:
        for r in rows:
            # FIX (root cause of "import สำเร็จแต่หาไม่เจอ" ที่เกิดซ้ำๆ): เดิมใช้
            # ON CONFLICT (asset_code, seq) DO NOTHING เฉยๆ — ปัญหาคือ "Undo import"
            # (ดู /hq/assets/import-batches/{batch_id}/undo ด้านล่าง) แค่ set is_active=false
            # ไม่เคยลบแถวจริง ดังนั้นถ้าเคย import แล้ว undo ไป asset_code+seq นั้นจะชน
            # unique constraint นี้ตลอดไป โดน DO NOTHING skip ทุกครั้งที่ import ซ้ำ
            # (ต่อให้เป็นไฟล์ถูกต้อง คนละไฟล์ก็ตาม) และเพราะ is_active=false มันจะไม่โผล่ใน
            # /hq/assets เลย กลายเป็น "หายไปถาวร" ทั้งที่ user ไม่ได้ทำอะไรผิด
            # ทางแก้: ถ้า conflict เกิดกับแถวที่ is_active=false อยู่แล้ว (เคยถูก undo)
            # ให้ reactivate + อัปเดตข้อมูลใหม่แทนที่จะ skip เงียบๆ — ส่วนแถวที่ยัง
            # is_active=true (ซ้ำจริงกับของที่ใช้งานอยู่) ยังคง skip เหมือนเดิม
            cur.execute("""
                INSERT INTO assets
                    (asset_code, seq, qr_key, location_code, location_name, name,
                     status, serial_no, purchase_date, qty, purchase_price,
                     accumulated_dep, net_book_value, department, import_batch_id, is_active, imported_at)
                VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,true,NOW())
                ON CONFLICT (asset_code, seq) DO UPDATE SET
                    qr_key = EXCLUDED.qr_key,
                    location_code = EXCLUDED.location_code,
                    location_name = EXCLUDED.location_name,
                    name = EXCLUDED.name,
                    status = EXCLUDED.status,
                    serial_no = EXCLUDED.serial_no,
                    purchase_date = EXCLUDED.purchase_date,
                    qty = EXCLUDED.qty,
                    purchase_price = EXCLUDED.purchase_price,
                    accumulated_dep = EXCLUDED.accumulated_dep,
                    net_book_value = EXCLUDED.net_book_value,
                    department = EXCLUDED.department,
                    import_batch_id = EXCLUDED.import_batch_id,
                    is_active = true,
                    imported_at = NOW()
                WHERE assets.is_active = false
            """, (r["asset_code"], r["seq"], r["qr_key"], r["location_code"], r["location_name"],
                  r["name"], r["status"], r["serial_no"], r["purchase_date"], r["qty"],
                  r["purchase_price"], r["accumulated_dep"], r["net_book_value"], r["department"], batch_id))
            if cur.rowcount:
                inserted += 1
            else:
                skipped += 1

        cur.execute("""
            INSERT INTO import_batches (batch_id, file_name, row_count, imported_by, status)
            VALUES (%s,%s,%s,%s,'active')
        """, (batch_id, file.filename, inserted, user["employee_id"]))
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import ล้มเหลว ไม่มีข้อมูลเข้าระบบ: {e}")

    return {"ok": True, "batch_id": batch_id, "inserted": inserted, "skipped_duplicates": skipped}


# ── Import จาก System Pro (Asset ใหม่ + Write-off) — ดู systempro_import.py ──
async def _systempro_read(file: UploadFile, user):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    content = await _read_upload_with_size_limit(file)
    try:
        return systempro_import.parse(content, file.filename)
    except systempro_import.ImportFileError as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/hq/assets/systempro/preview")
async def hq_systempro_preview(file: UploadFile = File(...), user=Depends(get_current_user), db=Depends(get_db)):
    parsed = await _systempro_read(file, user)
    plan = systempro_import.plan(db.cursor(), parsed["rows"])
    return {"file_name": file.filename, **systempro_import.summary(parsed, plan)}


@app.post("/hq/assets/systempro/confirm")
async def hq_systempro_confirm(file: UploadFile = File(...), include_review: str = Form("[]"),
                               user=Depends(get_current_user), db=Depends(get_db)):
    parsed = await _systempro_read(file, user)
    try:
        chosen = [str(x) for x in json.loads(include_review)]
    except (ValueError, TypeError):
        raise HTTPException(status_code=400, detail="include_review ต้องเป็น JSON list")
    batch_id = uuid.uuid4().hex
    cur = db.cursor()
    try:
        # คำนวณ plan ใหม่ฝั่ง server เสมอ ไม่เชื่อรายการจาก client
        plan = systempro_import.plan(cur, parsed["rows"])
        done = systempro_import.apply(cur, plan, batch_id, user["employee_id"], chosen)
        total = done["inserted"] + done["written_off"]
        if total:
            cur.execute("""
                INSERT INTO import_batches (batch_id, file_name, row_count, imported_by, status)
                VALUES (%s,%s,%s,%s,'active')
            """, (batch_id, file.filename, total, user["employee_id"]))
        db.commit()
    except Exception as e:
        db.rollback()
        raise HTTPException(status_code=500, detail=f"Import ล้มเหลว ไม่มีข้อมูลเข้าระบบ: {e}")
    return {"ok": True, "batch_id": batch_id if total else None, **done}


@app.get("/hq/assets/import-batches")
def hq_list_import_batches(db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("SELECT * FROM import_batches ORDER BY imported_at DESC LIMIT 50")
    return {"batches": [dict(r) for r in cur.fetchall()]}


@app.post("/hq/assets/import-batches/{batch_id}/undo")
def hq_undo_import_batch(batch_id: str, force: bool = False, db=Depends(get_db), user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    cur = db.cursor()
    cur.execute("SELECT status FROM import_batches WHERE batch_id = %s", (batch_id,))
    batch = cur.fetchone()
    if not batch:
        raise HTTPException(status_code=404, detail="ไม่พบ import batch นี้")
    if batch["status"] == "undone":
        raise HTTPException(status_code=400, detail="Batch นี้ถูก undo ไปแล้ว")

    # เช็คก่อนว่ามี scan_logs ผูกกับ asset ใน batch นี้แล้วหรือยัง — ถ้ามีและไม่ force
    # ให้แค่เตือนกลับไป ไม่ undo ทันที เพราะถ้า undo แล้วจะเหลือ scan_logs.asset_id
    # ที่ชี้ไปยัง asset ที่ is_active=false (ค้างเป็น dangling reference)
    cur.execute("""
        SELECT COUNT(*) AS cnt FROM scan_logs sl
        JOIN assets a ON a.id = sl.asset_id
        WHERE a.import_batch_id = %s
    """, (batch_id,))
    scan_count = cur.fetchone()["cnt"]
    if scan_count > 0 and not force:
        raise HTTPException(status_code=409, detail={
            "error": "has_linked_scans",
            "message": f"พบ scan log ที่ผูกกับ asset ใน batch นี้แล้ว {scan_count} รายการ — ถ้า undo ต่อ scan log เหล่านี้จะยังอ้างอิงถึง asset ที่ถูกซ่อนไป กรุณายืนยันอีกครั้งถ้าต้องการ undo จริงๆ",
            "scan_count": scan_count,
        })

    cur.execute("UPDATE assets SET is_active = false WHERE import_batch_id = %s", (batch_id,))
    undone_count = cur.rowcount
    # คืนสถานะรายการที่ batch นี้ตัดจำหน่าย (Import จาก System Pro)
    cur.execute("""
        UPDATE assets SET status = 'active', write_off_reason = NULL, write_off_remark = NULL,
               written_off_by = NULL, written_off_at = NULL
         WHERE status = 'disposed' AND write_off_remark LIKE %s
    """, (f"%[wo:{batch_id}]%",))
    restored_count = cur.rowcount
    cur.execute("UPDATE import_batches SET status = 'undone' WHERE batch_id = %s", (batch_id,))
    db.commit()
    return {"ok": True, "batch_id": batch_id, "undone_rows": undone_count, "restored_writeoffs": restored_count, "linked_scans_warned": scan_count}


# ════════════════════════════════════════════════════════════════
# BRANDED EXCEL EXPORT
# เดิม Export Excel ทำฝั่ง browser ล้วน (SheetJS ฟรี) ซึ่งใส่สี/ตัวหนา/โลโก้ไม่ได้จริง
# (เป็นข้อจำกัดของ library ฟรีตัวนั้น ไม่รองรับ write style กลับเข้าไฟล์ xlsx)
# ย้ายมาสร้างไฟล์ฝั่ง backend ด้วย openpyxl แทน เพราะใส่สี/ฟอนต์/border/freeze panes
# ได้เต็มรูปแบบ — frontend ส่งแค่ headers/rows ที่ filter ไว้แล้วมาให้ endpoint นี้จัดหน้าและคืนไฟล์
# ════════════════════════════════════════════════════════════════
BATA_RED = "C8102E"
BATA_RED_DARK = "AB0D27"
LIGHT_GRAY = "F5F5F7"

def _build_branded_workbook(req: ExportExcelRequest, exported_by: str):
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Report"

    n_cols = max(len(req.headers), 1)
    last_col_letter = get_column_letter(n_cols)

    thin = Side(style="thin", color="D0D0D5")
    border_all = Border(left=thin, right=thin, top=thin, bottom=thin)

    # แถว 1: Wordmark "BATA THAILAND" (ไม่มีไอคอนโลโก้ — ตามแบบที่เลือก: มินิมอล ไม่หนักเกินไป)
    ws.row_dimensions[1].height = 26
    ws["A1"].value = "BATA"
    ws["A1"].font = Font(name="Arial", size=18, bold=True, color=BATA_RED_DARK)
    ws["A1"].alignment = Alignment(horizontal="left", vertical="center")
    ws["B1"].value = "THAILAND"
    ws["B1"].font = Font(name="Arial", size=11, bold=True, color="444444")
    ws["B1"].alignment = Alignment(horizontal="left", vertical="center")

    # แถว 2: ชื่อรายงาน
    ws.merge_cells(f"A2:{last_col_letter}2")
    subtitle_cell = ws["A2"]
    subtitle_cell.value = "Fixed Asset Audit — " + req.title
    subtitle_cell.font = Font(name="Arial", size=11, bold=True, color="333333")
    subtitle_cell.alignment = Alignment(horizontal="left", vertical="center")

    # แถว 3: เส้นแดงบางๆ คั่น (เหมือน border-bottom สีแดงในเวอร์ชัน PDF)
    ws.row_dimensions[3].height = 4
    for c in range(1, n_cols + 1):
        ws.cell(row=3, column=c).fill = PatternFill("solid", fgColor=BATA_RED)

    # แถวข้อมูล meta (สาขา / วันที่ export / จำนวน / export โดยใคร)
    meta_rows = [
        ("Branch", req.branch_label),
        ("Exported At", datetime.now().strftime("%Y-%m-%d %H:%M")),
        ("Exported By", exported_by),
        ("Total Items", str(len(req.rows))),
    ]
    r = 4
    for label, value in meta_rows:
        ws.cell(row=r, column=1, value=label).font = Font(name="Arial", size=9, bold=True, color="777777")
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=n_cols)
        ws.cell(row=r, column=2, value=value).font = Font(name="Arial", size=9, color="333333")
        r += 1
    r += 1  # แถวว่างคั่น

    header_row = r
    for c, h in enumerate(req.headers, start=1):
        cell = ws.cell(row=header_row, column=c, value=h)
        cell.font = Font(name="Arial", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor=BATA_RED)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border_all
    r += 1

    for i, row_data in enumerate(req.rows):
        for c, val in enumerate(row_data, start=1):
            cell = ws.cell(row=r, column=c, value=val)
            cell.border = border_all
            cell.font = Font(name="Arial", size=10, color="222222")
            cell.alignment = Alignment(horizontal="left", vertical="center")
            if i % 2 == 1:
                cell.fill = PatternFill("solid", fgColor=LIGHT_GRAY)
        r += 1

    r += 2  # แถวว่างก่อนช่องเซ็นชื่อ
    ws.cell(row=r, column=1, value="ผู้ตรวจนับ (Auditor)").font = Font(name="Arial", size=9, bold=True)
    sig_col_2 = max(3, (n_cols // 2) + 1)
    ws.cell(row=r, column=sig_col_2, value="ผู้ตรวจสอบ / รับรอง (HQ)").font = Font(name="Arial", size=9, bold=True)
    r += 3
    ws.cell(row=r, column=1, value="ลงชื่อ ..................................... วันที่ ..................").font = Font(name="Arial", size=9)
    ws.cell(row=r, column=sig_col_2, value="ลงชื่อ ..................................... วันที่ ..................").font = Font(name="Arial", size=9)

    ws.freeze_panes = ws.cell(row=header_row + 1, column=1)
    ws.column_dimensions["A"].width = 20
    for c in range(2, n_cols + 1):
        ws.column_dimensions[get_column_letter(c)].width = 22

    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf

@app.post("/hq/export/excel")
def hq_export_excel(req: ExportExcelRequest, user=Depends(get_current_user)):
    if user["role"] != "hq_admin":
        raise HTTPException(status_code=403, detail="HQ admin only")
    if not req.headers or req.rows is None:
        raise HTTPException(status_code=400, detail="ต้องมี headers และ rows")
    buf = _build_branded_workbook(req, exported_by=user.get("employee_id") or user.get("full_name") or "—")
    filename = req.filename or "export.xlsx"
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'}
    )


# ════════════════════════════════════════════════════════════════
# HEALTH CHECK
# ════════════════════════════════════════════════════════════════
@app.get("/")
def root():
    return {"status": "ok", "service": "Bata Asset Audit API", "version": "1.2.0"}

@app.get("/health")
def health(db=Depends(get_db)):
    cur = db.cursor()
    cur.execute("SELECT COUNT(*) as cnt FROM assets")
    cnt = cur.fetchone()["cnt"]
    return {"status": "ok", "assets_in_db": cnt}

import wh_import
wh_import.register(app, get_db, get_current_user)

import branch_audit_export
branch_audit_export.register(app, get_current_user)
