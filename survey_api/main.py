"""Store Computer Asset Survey API (Phase 1)

- สาขาเลือกรหัสสาขาอย่างเดียว (ไม่มีรหัสผ่าน) -> ป้องกันด้วย rate limit + audit log + HQ ตรวจก่อนเชื่อถือ
- ฝั่ง HQ ตรวจ token ผ่าน Supabase ของ Payslip (app_metadata.role = editor/viewer)
- อ่านตาราง assets ผ่าน view survey_register_v เท่านั้น ไม่แก้ assets
"""
import collections
import contextlib
import datetime
import hashlib
import io
import os
import re
import threading
import time
from typing import Optional

import psycopg2
import psycopg2.extras
import psycopg2.pool
import requests
from fastapi import Depends, FastAPI, File, Header, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

import serial_match

VERSION = "0.1.0"
ASSET_TYPES = ["all_in_one", "scanner", "printer_tm80", "cash_drawer", "ups"]
MAX_PHOTO_BYTES = 8 * 1024 * 1024
MAX_POS = 20

app = FastAPI(title="Store Survey API", version=VERSION)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[o.strip() for o in os.environ.get("ALLOWED_ORIGINS", "").split(",") if o.strip()],
    allow_methods=["GET", "POST", "PUT", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)

# ---------------------------------------------------------------- DB
_pool = None
_pool_lock = threading.Lock()


def _get_pool():
    global _pool
    with _pool_lock:
        if _pool is None:
            _pool = psycopg2.pool.ThreadedConnectionPool(1, 8, os.environ["DATABASE_URL"])
        return _pool


@contextlib.contextmanager
def db():
    pool = _get_pool()
    conn = pool.getconn()
    try:
        with conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
            yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        pool.putconn(conn)


def audit(cur, actor: str, action: str, store_code: Optional[str], detail: Optional[dict] = None):
    cur.execute(
        "INSERT INTO survey_audit_log(store_code, actor, action, detail) VALUES (%s,%s,%s,%s)",
        (store_code, actor, action, psycopg2.extras.Json(detail or {})),
    )


# ---------------------------------------------------------------- rate limit
class Limiter:
    def __init__(self):
        self.h = collections.defaultdict(collections.deque)
        self.lock = threading.Lock()

    def hit(self, key: str, limit: int, window: int = 60):
        now = time.monotonic()
        with self.lock:
            if len(self.h) > 20000:
                self.h.clear()
            q = self.h[key]
            while q and now - q[0] > window:
                q.popleft()
            if len(q) >= limit:
                raise HTTPException(429, "ส่งคำขอถี่เกินไป กรุณารอสักครู่แล้วลองใหม่")
            q.append(now)


LIM = Limiter()


def client_ip(request: Request) -> str:
    xff = request.headers.get("x-forwarded-for")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


# ---------------------------------------------------------------- helpers
def current_round(cur):
    cur.execute("SELECT id, name, start_date, due_date FROM survey_rounds WHERE status='open' LIMIT 1")
    r = cur.fetchone()
    if not r:
        raise HTTPException(409, "ยังไม่มีรอบสำรวจที่เปิดอยู่")
    return r


def clean_serial(s: Optional[str]) -> Optional[str]:
    if s is None:
        return None
    s = re.sub(r"\s+", "", s.strip()).upper()
    return s or None


# serial_norm เป็น generated column ในฐานข้อมูล ห้าม UPDATE ค่าตรงๆ (เขียนแล้ว Postgres ตอบ GeneratedAlways)
def set_serial(cur, sub_id: int, serial: Optional[str], source: Optional[str]):
    if serial is None:
        cur.execute(
            "UPDATE survey_submissions SET serial_confirmed=NULL, serial_source=NULL, "
            "match_result='pending', matched_asset_id=NULL, updated_at=now() WHERE id=%s",
            (sub_id,),
        )
    else:
        cur.execute(
            "UPDATE survey_submissions SET serial_confirmed=%s, serial_source=%s, "
            "match_result='pending', matched_asset_id=NULL, updated_at=now() WHERE id=%s",
            (serial, source, sub_id),
        )


_reg_cache = {"t": 0.0, "rows": []}


def _register_rows(cur):
    """รายการใน Register ที่มี Serial (แคช 60 วินาที) ใช้หาคู่ใกล้เคียง"""
    if time.time() - _reg_cache["t"] > 60:
        cur.execute("SELECT asset_id, store_code, asset_code, serial_norm FROM survey_register_v WHERE COALESCE(serial_norm,'') <> ''")
        _reg_cache["rows"] = [dict(r) for r in cur.fetchall()]
        _reg_cache["t"] = time.time()
    return _reg_cache["rows"]


def _safe(cur, fn, default=None):
    """ทำส่วนเสริม (คู่ใกล้เคียง/ที่เคยยืนยัน) โดยไม่ให้ทำลายการจับคู่หลักถ้าตารางใหม่ยังไม่ได้สร้าง"""
    cur.execute("SAVEPOINT sm")
    try:
        r = fn()
        cur.execute("RELEASE SAVEPOINT sm")
        return r
    except psycopg2.Error:
        cur.execute("ROLLBACK TO SAVEPOINT sm")
        return default


def run_match(cur, sub_id: int):
    """จับคู่ Serial ของแถวนี้กับ Register -> ไม่แก้ assets
    เก็บเหตุผล/คู่ใกล้เคียงไว้ใน match_detail (jsonb) ให้ HQ เห็นว่าทำไมจับไม่ได้และตัวไหนต่าง"""
    cur.execute(
        "SELECT id, round_id, store_code, serial_norm, has_device FROM survey_submissions WHERE id=%s", (sub_id,)
    )
    s = cur.fetchone()
    if not s or not s["has_device"] or not s["serial_norm"]:
        _write_match(cur, sub_id, "pending", None, None)
        return "pending"
    cur.execute(
        "SELECT store_code, pos_no FROM survey_submissions WHERE round_id=%s AND serial_norm=%s AND id<>%s "
        "AND has_device AND status IN ('submitted','verified')",
        (s["round_id"], s["serial_norm"], sub_id),
    )
    dups = cur.fetchall()
    cur.execute("SELECT asset_id, store_code FROM survey_register_v WHERE serial_norm=%s", (s["serial_norm"],))
    regs = cur.fetchall()
    asset_id = None
    detail = None
    if dups:
        result = "duplicate"
        detail = {"reason": "duplicate", "others": [{"store_code": d["store_code"], "pos_no": d["pos_no"]} for d in dups[:5]]}
    elif not regs:
        result = "not_in_register"
        learned = _safe(cur, lambda: _learned_ids(cur, s["serial_norm"]), set())
        rows = _register_rows(cur)
        hit = [r for r in rows if r["asset_id"] in learned]
        if hit:   # HQ เคยยืนยันคู่นี้แล้ว (พิมพ์ผิดแบบเดิม) -> จับให้อัตโนมัติ
            same = [r for r in hit if r["store_code"] == s["store_code"]]
            pick = (same or hit)[0]
            result = "match" if same else "branch_mismatch"
            asset_id = pick["asset_id"]
            detail = {"reason": "learned", "master_store": pick["store_code"]}   # ข้อความแสดงผลอยู่ฝั่งหน้าเว็บ
        else:
            cands = serial_match.analyze(s["serial_norm"], s["store_code"], rows, learned)
            no_serial = _safe(cur, lambda: _store_no_serial_count(cur, s["store_code"]), 0)
            detail = {"reason": "not_in_register", "candidates": cands, "store_no_serial": no_serial}
            # Serial ตรงกับเครื่องที่ ERP ตัดจำหน่ายแล้ว (สถานะ T) -> บอกเหตุผลนี้แทน "ไม่พบ" (match_result ยังเป็น not_in_register)
            wo = _safe(cur, lambda: _written_off_rows(cur, s["serial_norm"]), [])
            if wo:
                detail["reason"] = "written_off"
                detail["written_off"] = wo
    else:
        same = [r for r in regs if r["store_code"] == s["store_code"]]
        if same:
            result, asset_id = "match", same[0]["asset_id"]
        else:
            ms = regs[0]["store_code"] or ""
            if ms.startswith("9"):
                # อยู่ในคลัง/ออฟฟิศ (9xxxx) = เครื่องมีอยู่จริงในทะเบียน แค่ต้องโอนย้ายในระบบมาที่สาขา -> นับเป็นตรงทะเบียน
                result, asset_id = "match", regs[0]["asset_id"]
                detail = {"reason": "in_stock", "master_store": ms}
            else:
                result, asset_id = "branch_mismatch", regs[0]["asset_id"]
                detail = {"reason": "branch_mismatch", "master_store": ms}
    _write_match(cur, sub_id, result, asset_id, detail)
    return result


_seq_ok = {"v": False}


def _seq_sql(cur):
    """(คอลัมน์, JOIN) สำหรับ SEQ ของ asset ที่จับคู่ — ใช้ view survey_asset_seq_v (migration_011); ถ้ายังไม่ได้สร้างจะคืน NULL ไม่ให้หน้าพัง"""
    if not _seq_ok["v"]:
        _seq_ok["v"] = bool(_safe(cur, lambda: (cur.execute("SELECT 1 FROM survey_asset_seq_v LIMIT 1"), True)[1], False))
    if _seq_ok["v"]:
        return "q.seq AS asset_seq", " LEFT JOIN survey_asset_seq_v q ON q.asset_id = x.matched_asset_id "
    return "NULL::text AS asset_seq", " "


def _written_off_rows(cur, serial_norm):
    """เครื่องที่ตัดจำหน่ายแล้ว (assets.status<>'active') ที่ Serial ตรงกัน — อ่านจาก view survey_written_off_v (migration_008)"""
    cur.execute(
        "SELECT asset_id, asset_code, seq, asset_name, store_code, location_code, purchase_date, written_off_at, "
        "write_off_reason, write_off_remark FROM survey_written_off_v WHERE serial_norm=%s ORDER BY written_off_at DESC NULLS LAST LIMIT 3",
        (serial_norm,),
    )
    out = []
    for r in cur.fetchall():
        note = re.sub(r"\s*\[wo:[^\]]*\]", "", r["write_off_remark"] or "").strip()
        out.append({
            "asset_id": r["asset_id"], "asset_code": r["asset_code"], "seq": r["seq"], "name": r["asset_name"],
            "location": r["location_code"], "purchase_date": r["purchase_date"].isoformat() if r["purchase_date"] else None,
            "disposed_at": r["written_off_at"].date().isoformat() if r["written_off_at"] else None,
            "type": r["write_off_reason"], "note": note,
        })
    return out


def _learned_ids(cur, serial_norm):
    cur.execute("SELECT asset_id FROM survey_serial_confirmations WHERE serial_norm=%s", (serial_norm,))
    return {r["asset_id"] for r in cur.fetchall()}


def _store_no_serial_count(cur, store_code):
    cur.execute("SELECT COUNT(*) AS n FROM survey_register_v WHERE store_code=%s AND COALESCE(serial_norm,'')=''", (store_code,))
    return cur.fetchone()["n"]


def _write_match(cur, sub_id, result, asset_id, detail):
    payload = psycopg2.extras.Json(detail) if detail is not None else None
    ok = _safe(cur, lambda: cur.execute(
        "UPDATE survey_submissions SET match_result=%s, matched_asset_id=%s, match_detail=%s, updated_at=now() WHERE id=%s",
        (result, asset_id, payload, sub_id)) or True, False)
    if not ok:   # ยังไม่ได้รัน migration_007 (ไม่มีคอลัมน์ match_detail) -> เก็บเฉพาะผลหลักเหมือนเดิม
        cur.execute(
            "UPDATE survey_submissions SET match_result=%s, matched_asset_id=%s, updated_at=now() WHERE id=%s",
            (result, asset_id, sub_id),
        )


def sniff_image(b: bytes) -> Optional[str]:
    if b[:3] == b"\xff\xd8\xff":
        return "jpg"
    if b[:8] == b"\x89PNG\r\n\x1a\n":
        return "png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP":
        return "webp"
    return None


def _cld_sign(params: dict) -> str:
    base = "&".join(f"{k}={v}" for k, v in sorted(params.items()))
    return hashlib.sha1((base + os.environ["CLOUDINARY_API_SECRET"]).encode()).hexdigest()


def cloud_upload(data: bytes, public_id: str) -> dict:
    ts = int(time.time())
    sig = _cld_sign({"public_id": public_id, "timestamp": ts})
    r = requests.post(
        f"https://api.cloudinary.com/v1_1/{os.environ['CLOUDINARY_CLOUD_NAME']}/image/upload",
        data={"api_key": os.environ["CLOUDINARY_API_KEY"], "timestamp": ts, "public_id": public_id, "signature": sig},
        files={"file": ("photo", data)},
        timeout=40,
    )
    if r.status_code != 200:
        raise HTTPException(502, "อัปโหลดรูปไม่สำเร็จ กรุณาลองใหม่")
    j = r.json()
    return {"url": j["secure_url"], "public_id": j["public_id"]}


def cloud_destroy(public_id: Optional[str]):
    if not public_id:
        return
    try:
        ts = int(time.time())
        sig = _cld_sign({"public_id": public_id, "timestamp": ts})
        requests.post(
            f"https://api.cloudinary.com/v1_1/{os.environ['CLOUDINARY_CLOUD_NAME']}/image/destroy",
            data={"api_key": os.environ["CLOUDINARY_API_KEY"], "timestamp": ts, "public_id": public_id, "signature": sig},
            timeout=15,
        )
    except Exception:
        pass  # ลบรูปเก่าไม่สำเร็จไม่ควรทำให้คำขอหลักล้ม


# ---------------------------------------------------------------- store side (ไม่มีรหัสผ่าน)
def store_ctx(store_code: str, request: Request):
    if not re.fullmatch(r"\d{5}", store_code):
        raise HTTPException(400, "รหัสสาขาต้องเป็นตัวเลข 5 หลัก")
    ip = client_ip(request)
    LIM.hit(f"ip:{ip}", 120)
    LIM.hit(f"st:{store_code}", 300)
    with db() as cur:
        cur.execute("SELECT store_code, name, zone_code FROM survey_stores WHERE store_code=%s AND in_scope", (store_code,))
        st = cur.fetchone()
    if not st:
        raise HTTPException(404, "ไม่พบสาขานี้ในรายการสำรวจ")
    return {"store_code": st["store_code"], "name": st["name"], "zone": st["zone_code"], "ip": ip}


@app.get("/health")
def health():
    return {"status": "ok", "version": VERSION}


@app.get("/stores")
def list_stores(request: Request):
    """หน้าแรก: รายการสาขาที่ in_scope + สถานะในรอบที่เปิดอยู่ (เห็นแค่รหัส/ชื่อ/สถานะ)"""
    LIM.hit(f"ip:{client_ip(request)}", 60)
    with db() as cur:
        cur.execute("SELECT id, name, due_date FROM survey_rounds WHERE status='open' LIMIT 1")
        rnd = cur.fetchone()
        prog = {}
        if rnd:
            cur.execute(
                "SELECT store_code, COUNT(*) AS n, "
                "COUNT(*) FILTER (WHERE status IN ('submitted','verified')) AS done, "
                "COUNT(*) FILTER (WHERE status='returned') AS returned "
                "FROM survey_submissions WHERE round_id=%s GROUP BY store_code",
                (rnd["id"],),
            )
            prog = {r["store_code"]: r for r in cur.fetchall()}
        cur.execute("SELECT store_code, name, zone_code FROM survey_stores WHERE in_scope ORDER BY store_code")
        out = []
        for s in cur.fetchall():
            p = prog.get(s["store_code"])
            if not p:
                state = "not_started"
            elif p["returned"]:
                state = "returned"
            elif p["done"] == p["n"]:
                state = "submitted"
            else:
                state = "in_progress"
            out.append({"store_code": s["store_code"], "name": s["name"], "zone": s["zone_code"], "state": state})
    return {"round": rnd and {"id": rnd["id"], "name": rnd["name"], "due_date": rnd["due_date"]}, "stores": out}


def _items(cur, round_id, store_code):
    cur.execute(
        "SELECT id, pos_no, asset_type, has_device, serial_confirmed AS serial, serial_source, photo_url, remark, "
        "match_result, status, hq_note FROM survey_submissions WHERE round_id=%s AND store_code=%s "
        "ORDER BY pos_no, array_position(%s::text[], asset_type)",
        (round_id, store_code, ASSET_TYPES),
    )
    return cur.fetchall()


def _add_pos(cur, round_id, store_code, pos_no):
    for t in ASSET_TYPES:
        cur.execute(
            "INSERT INTO survey_submissions(round_id, store_code, pos_no, asset_type) VALUES (%s,%s,%s,%s) "
            "ON CONFLICT DO NOTHING",
            (round_id, store_code, pos_no, t),
        )


@app.get("/stores/{store_code}/state")
def store_state(ctx=Depends(store_ctx)):
    with db() as cur:
        rnd = current_round(cur)
        cur.execute("SELECT 1 FROM survey_submissions WHERE round_id=%s AND store_code=%s LIMIT 1", (rnd["id"], ctx["store_code"]))
        if not cur.fetchone():
            _add_pos(cur, rnd["id"], ctx["store_code"], 1)
            audit(cur, f"store:{ctx['store_code']}@{ctx['ip']}", "start", ctx["store_code"], {"round": rnd["id"]})
        items = _items(cur, rnd["id"], ctx["store_code"])
    return {"store": {"store_code": ctx["store_code"], "name": ctx["name"]}, "round": rnd, "items": items}


class ItemIn(BaseModel):
    has_device: bool
    serial: Optional[str] = Field(None, max_length=60)
    remark: Optional[str] = Field(None, max_length=500)


def _lock_item(cur, store_code, pos_no, asset_type):
    rnd = current_round(cur)
    if asset_type not in ASSET_TYPES:
        raise HTTPException(400, "ประเภทอุปกรณ์ไม่ถูกต้อง")
    cur.execute(
        "SELECT * FROM survey_submissions WHERE round_id=%s AND store_code=%s AND pos_no=%s AND asset_type=%s FOR UPDATE",
        (rnd["id"], store_code, pos_no, asset_type),
    )
    row = cur.fetchone()
    if not row:
        raise HTTPException(404, "ไม่พบรายการนี้")
    if row["status"] not in ("draft", "returned"):
        raise HTTPException(409, "รายการนี้ส่งแล้ว แก้ไขไม่ได้ (รอ HQ ตรวจหรือส่งกลับ)")
    return rnd, row


@app.put("/stores/{store_code}/items/{pos_no}/{asset_type}")
def save_item(pos_no: int, asset_type: str, body: ItemIn, ctx=Depends(store_ctx)):
    actor = f"store:{ctx['store_code']}@{ctx['ip']}"
    old_photo = None
    with db() as cur:
        rnd, row = _lock_item(cur, ctx["store_code"], pos_no, asset_type)
        if not body.has_device:
            old_photo = row["photo_public_id"]
            cur.execute(
                "UPDATE survey_submissions SET has_device=false, serial_ocr=NULL, serial_confirmed=NULL, "
                "serial_source=NULL, photo_url=NULL, photo_public_id=NULL, match_result='pending', matched_asset_id=NULL, "
                "remark=%s, updated_at=now() WHERE id=%s",
                (body.remark, row["id"]),
            )
        else:
            cur.execute("UPDATE survey_submissions SET has_device=true, remark=%s, updated_at=now() WHERE id=%s",
                        (body.remark, row["id"]))
            if "serial" in body.model_fields_set and row["serial_source"] != "hq":
                set_serial(cur, row["id"], clean_serial(body.serial), "store")
        audit(cur, actor, "save_item", ctx["store_code"], {"pos": pos_no, "type": asset_type, "has_device": body.has_device})
    cloud_destroy(old_photo)
    return {"ok": True}


@app.post("/stores/{store_code}/items/{pos_no}/{asset_type}/photo")
def upload_photo(pos_no: int, asset_type: str, file: UploadFile = File(...), ctx=Depends(store_ctx)):
    LIM.hit(f"photo:{ctx['ip']}", 40)
    data = file.file.read(MAX_PHOTO_BYTES + 1)
    if len(data) > MAX_PHOTO_BYTES:
        raise HTTPException(413, "รูปใหญ่เกิน 8 MB")
    if not sniff_image(data):
        raise HTTPException(415, "รับเฉพาะรูป JPG, PNG หรือ WEBP")
    actor = f"store:{ctx['store_code']}@{ctx['ip']}"
    with db() as cur:
        rnd, row = _lock_item(cur, ctx["store_code"], pos_no, asset_type)
    pid = f"store-survey/{ctx['store_code']}/{rnd['id']}/{pos_no}_{asset_type}_{int(time.time())}"
    up = cloud_upload(data, pid)
    with db() as cur:
        rnd, row = _lock_item(cur, ctx["store_code"], pos_no, asset_type)
        cur.execute(
            "UPDATE survey_submissions SET has_device=true, photo_url=%s, photo_public_id=%s, updated_at=now() WHERE id=%s",
            (up["url"], up["public_id"], row["id"]),
        )
        audit(cur, actor, "photo", ctx["store_code"], {"pos": pos_no, "type": asset_type, "public_id": up["public_id"]})
    cloud_destroy(row["photo_public_id"])
    return {"ok": True, "photo_url": up["url"]}


@app.post("/stores/{store_code}/pos")
def add_pos(ctx=Depends(store_ctx)):
    with db() as cur:
        rnd = current_round(cur)
        cur.execute("SELECT COALESCE(MAX(pos_no),0) AS m FROM survey_submissions WHERE round_id=%s AND store_code=%s",
                    (rnd["id"], ctx["store_code"]))
        nxt = cur.fetchone()["m"] + 1
        if nxt > MAX_POS:
            raise HTTPException(409, f"เพิ่มได้สูงสุด {MAX_POS} ชุด")
        _add_pos(cur, rnd["id"], ctx["store_code"], nxt)
        audit(cur, f"store:{ctx['store_code']}@{ctx['ip']}", "add_pos", ctx["store_code"], {"pos": nxt})
    return {"ok": True, "pos_no": nxt}


class SubmitIn(BaseModel):
    counted_by: str = Field(..., min_length=2, max_length=80)


@app.post("/stores/{store_code}/submit")
def submit(body: SubmitIn, ctx=Depends(store_ctx)):
    actor = f"store:{ctx['store_code']}@{ctx['ip']}"
    with db() as cur:
        rnd = current_round(cur)
        cur.execute(
            "SELECT id, pos_no, asset_type, has_device, serial_confirmed, photo_url, status FROM survey_submissions "
            "WHERE round_id=%s AND store_code=%s FOR UPDATE",
            (rnd["id"], ctx["store_code"]),
        )
        rows = cur.fetchall()
        if not rows:
            raise HTTPException(409, "ยังไม่มีรายการให้ส่ง")
        todo = [r for r in rows if r["status"] in ("draft", "returned")]
        if not todo:
            raise HTTPException(409, "ส่งครบแล้ว")
        incomplete = [{"pos_no": r["pos_no"], "asset_type": r["asset_type"]} for r in todo
                      if r["has_device"] and not r["serial_confirmed"] and not r["photo_url"]]
        if incomplete:
            raise HTTPException(422, {"message": "ยังมีรายการที่ไม่มีรูปหรือเลข Serial (หรือยังไม่ได้เลือกว่าไม่มีอุปกรณ์)",
                                      "incomplete": incomplete})
        ids = [r["id"] for r in todo]
        cur.execute(
            "UPDATE survey_submissions SET status='submitted', counted_by=%s, submitted_by=%s, submitted_at=now(), "
            "hq_note=NULL, updated_at=now() WHERE id = ANY(%s)",
            (body.counted_by.strip(), actor, ids),
        )
        results = collections.Counter(run_match(cur, i) for i in ids)
        audit(cur, actor, "submit", ctx["store_code"], {"rows": len(ids), "counted_by": body.counted_by.strip(),
                                                         "match": dict(results)})
    return {"ok": True, "submitted": len(ids), "match": dict(results)}


# ---------------------------------------------------------------- HQ (Supabase token)
_tok_cache = {}


def _fixasset_user(token):
    """token จาก Fix Asset Dashboard (สุ่ม hex ไม่มีจุด) — ตรวจกับ Fix Asset API ด้วย endpoint ที่เฉพาะ hq_admin เรียกผ่าน
    (GET /hq/employees: 200 = token ใช้ได้และเป็น hq_admin, 401/403 = ไม่ใช่) แล้วให้สิทธิ์ editor
    ไม่แก้ฝั่ง Fix Asset; แคชผล 60 วินาทีเหมือน Supabase"""
    fa = os.environ.get("FIXASSET_API", "https://bata-asset-api-production.up.railway.app").rstrip("/")
    try:
        r = requests.get(fa + "/hq/employees", headers={"Authorization": f"Bearer {token}"}, timeout=10)
    except requests.RequestException:
        raise HTTPException(503, "ตรวจสอบสิทธิ์กับ Fix Asset ไม่ได้ในขณะนี้")
    if r.status_code in (401, 403):
        raise HTTPException(401, "เซสชัน Fix Asset หมดอายุหรือไม่ใช่ HQ admin กรุณาเข้าสู่ระบบ Dashboard ใหม่")
    if r.status_code != 200:
        raise HTTPException(503, "ตรวจสอบสิทธิ์กับ Fix Asset ไม่ได้ในขณะนี้")
    u = {"email": "fixasset:hq_admin", "role": "editor"}
    if len(_tok_cache) > 500:
        _tok_cache.clear()
    _tok_cache[token] = {"u": u, "t": time.time()}
    return u


def hq_user(authorization: Optional[str] = Header(None)):
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "ต้องเข้าสู่ระบบ")
    token = authorization[7:].strip()
    hit = _tok_cache.get(token)
    if hit and time.time() - hit["t"] < 60:
        return hit["u"]
    if "." not in token:
        return _fixasset_user(token)
    try:
        r = requests.get(
            os.environ["SUPABASE_URL"].rstrip("/") + "/auth/v1/user",
            headers={"apikey": os.environ["SUPABASE_ANON_KEY"], "Authorization": f"Bearer {token}"},
            timeout=8,
        )
    except requests.RequestException:
        raise HTTPException(503, "ตรวจสอบสิทธิ์ไม่ได้ในขณะนี้")
    if r.status_code != 200:
        raise HTTPException(401, "token ไม่ถูกต้องหรือหมดอายุ")
    j = r.json()
    role = (j.get("app_metadata") or {}).get("role")
    if role not in ("editor", "viewer"):
        raise HTTPException(403, "ไม่มีสิทธิ์ฝั่ง HQ")
    u = {"email": j.get("email") or j.get("id"), "role": role}
    if len(_tok_cache) > 500:
        _tok_cache.clear()
    _tok_cache[token] = {"u": u, "t": time.time()}
    return u


def hq_editor(u=Depends(hq_user)):
    if u["role"] != "editor":
        raise HTTPException(403, "ต้องเป็น editor")
    return u


class RoundIn(BaseModel):
    name: str = Field(..., min_length=2, max_length=100)
    start_date: datetime.date
    due_date: datetime.date


@app.get("/hq/rounds")
def hq_rounds(u=Depends(hq_user)):
    with db() as cur:
        cur.execute("SELECT id, name, start_date, due_date, status, created_by, created_at FROM survey_rounds ORDER BY id DESC")
        return cur.fetchall()


@app.post("/hq/rounds")
def hq_create_round(body: RoundIn, u=Depends(hq_editor)):
    if body.due_date < body.start_date:
        raise HTTPException(400, "วันครบกำหนดต้องไม่ก่อนวันเริ่ม")
    with db() as cur:
        cur.execute("INSERT INTO survey_rounds(name,start_date,due_date,created_by) VALUES (%s,%s,%s,%s) RETURNING id",
                    (body.name, body.start_date, body.due_date, u["email"]))
        rid = cur.fetchone()["id"]
        audit(cur, u["email"], "create_round", None, {"round": rid})
    return {"id": rid}


@app.post("/hq/rounds/{round_id}/stores/{store_code}/review")
def hq_store_review(round_id: int, store_code: str, u=Depends(hq_editor)):
    """HQ ยืนยันว่าตรวจสาขานี้เสร็จแล้ว (แม้ยังมีรายการผิดปกติที่แก้ไม่ได้ เช่น ตัดจำหน่าย T/หาไม่เจอ)"""
    with db() as cur:
        cur.execute("SELECT 1 FROM survey_rounds WHERE id=%s", (round_id,))
        if not cur.fetchone():
            raise HTTPException(404, "ไม่พบรอบ")
        cur.execute(
            "SELECT COUNT(*) AS n, COUNT(*) FILTER (WHERE status='draft') AS draft, "
            "COUNT(*) FILTER (WHERE match_result IN ('branch_mismatch','not_in_register','duplicate')) AS issues "
            "FROM survey_submissions WHERE round_id=%s AND store_code=%s", (round_id, store_code))
        c = cur.fetchone()
        if not c["n"]:
            raise HTTPException(400, "สาขานี้ยังไม่ส่งรายการ")
        if c["draft"]:
            raise HTTPException(400, "สาขานี้ยังมีรายการที่ไม่ได้ส่ง (กำลังกรอก)")
        cur.execute(
            "INSERT INTO survey_store_reviews(round_id, store_code, reviewed_by, reviewed_at, issues) VALUES (%s,%s,%s,now(),%s) "
            "ON CONFLICT (round_id, store_code) DO UPDATE SET reviewed_by=EXCLUDED.reviewed_by, reviewed_at=now(), issues=EXCLUDED.issues",
            (round_id, store_code, u["email"], c["issues"]))
        audit(cur, u["email"], "review_store", store_code, {"round": round_id, "issues": c["issues"]})
    return {"ok": True, "issues": c["issues"]}


@app.delete("/hq/rounds/{round_id}/stores/{store_code}/review")
def hq_store_unreview(round_id: int, store_code: str, u=Depends(hq_editor)):
    with db() as cur:
        cur.execute("DELETE FROM survey_store_reviews WHERE round_id=%s AND store_code=%s", (round_id, store_code))
        audit(cur, u["email"], "unreview_store", store_code, {"round": round_id})
    return {"ok": True}


# ต้องประกาศก่อน /hq/rounds/{round_id}/{action} ไม่งั้น {action} จะดัก 'rematch' แล้วตอบ 404
@app.post("/hq/rounds/{round_id}/rematch")
def hq_rematch(round_id: int, u=Depends(hq_editor)):
    """จับคู่ Serial ใหม่ทั้งรอบ (หลังปรับกฎ/เพิ่มข้อมูลทะเบียน) — ไม่แตะ status/การยืนยันของ HQ แก้เฉพาะผลจับคู่"""
    changed = {}
    with db() as cur:
        cur.execute("SELECT id, match_result FROM survey_submissions WHERE round_id=%s AND has_device AND COALESCE(serial_norm,'') <> '' ORDER BY id", (round_id,))
        rows = cur.fetchall()
        _reg_cache["t"] = 0
        for r in rows:
            new = run_match(cur, r["id"])
            if new != r["match_result"]:
                k = f'{r["match_result"]}->{new}'
                changed[k] = changed.get(k, 0) + 1
        audit(cur, u["email"], "rematch_round", None, {"round": round_id, "rows": len(rows), "changed": changed})
    return {"ok": True, "rows": len(rows), "changed": changed}


@app.post("/hq/rounds/{round_id}/{action}")
def hq_round_action(round_id: int, action: str, u=Depends(hq_editor)):
    if action not in ("open", "close"):
        raise HTTPException(404)
    with db() as cur:
        try:
            cur.execute("UPDATE survey_rounds SET status=%s WHERE id=%s RETURNING id",
                        ("open" if action == "open" else "closed", round_id))
        except psycopg2.errors.UniqueViolation:
            raise HTTPException(409, "มีรอบที่เปิดอยู่แล้ว ปิดรอบนั้นก่อน")
        if not cur.fetchone():
            raise HTTPException(404, "ไม่พบรอบ")
        audit(cur, u["email"], f"round_{action}", None, {"round": round_id})
    return {"ok": True}


@app.delete("/hq/rounds/{round_id}")
def hq_delete_round(round_id: int, u=Depends(hq_editor)):
    """ลบรอบได้เฉพาะรอบที่ไม่ได้เปิดอยู่ และสาขายังไม่ได้กรอกข้อมูลจริง
    (แถวร่างเปล่าที่ระบบสร้างตอนเปิดดูสาขาจะถูกลบไปพร้อมกัน)"""
    with db() as cur:
        cur.execute("SELECT id, name, status FROM survey_rounds WHERE id=%s FOR UPDATE", (round_id,))
        rnd = cur.fetchone()
        if not rnd:
            raise HTTPException(404, "ไม่พบรอบ")
        if rnd["status"] == "open":
            raise HTTPException(409, "รอบนี้เปิดอยู่ ปิดรอบก่อนจึงจะลบได้")
        cur.execute(
            "SELECT COUNT(*) AS n FROM survey_submissions WHERE round_id=%s AND "
            "(status <> 'draft' OR has_device = false OR photo_public_id IS NOT NULL OR serial_confirmed IS NOT NULL OR remark IS NOT NULL)",
            (round_id,),
        )
        if cur.fetchone()["n"] > 0:
            raise HTTPException(409, "รอบนี้มีข้อมูลที่สาขากรอกไว้แล้ว ลบไม่ได้ (ใช้การปิดรอบแทน)")
        cur.execute("DELETE FROM survey_submissions WHERE round_id=%s", (round_id,))
        empty_rows = cur.rowcount
        cur.execute("DELETE FROM survey_rounds WHERE id=%s", (round_id,))
        audit(cur, u["email"], "delete_round", None, {"round": round_id, "name": rnd["name"], "status": rnd["status"], "empty_rows": empty_rows})
    return {"ok": True, "deleted_empty_rows": empty_rows}


@app.get("/hq/summary")
def hq_summary(round_id: int, u=Depends(hq_user)):
    base_cols = (
            "COUNT(x.id) AS rows, "
            "COUNT(x.id) FILTER (WHERE x.status='draft') AS draft, "
            "COUNT(x.id) FILTER (WHERE x.status='submitted') AS submitted, "
            "COUNT(x.id) FILTER (WHERE x.status='verified') AS verified, "
            "COUNT(x.id) FILTER (WHERE x.status='returned') AS returned, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.serial_confirmed IS NULL AND x.photo_url IS NOT NULL) AS need_serial, "
            "COUNT(x.id) FILTER (WHERE x.match_result IN ('branch_mismatch','not_in_register','duplicate')) AS issues, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='match') AS m_match, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='not_in_register' AND COALESCE(to_jsonb(x)->'match_detail'->>'reason','') <> 'written_off') AS m_notreg, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='not_in_register' AND COALESCE(to_jsonb(x)->'match_detail'->>'reason','') = 'written_off') AS m_wo, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='branch_mismatch') AS m_branch, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='duplicate') AS m_dup, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.match_result='pending' AND x.status<>'draft') AS m_pending, "
            "COUNT(x.id) FILTER (WHERE x.has_device=false AND x.status<>'draft') AS no_device, "
            "COUNT(x.id) FILTER (WHERE x.has_device AND x.status='submitted' AND x.match_result<>'match') AS open_items ")
    with db() as cur:
        def with_review():
            cur.execute(
                "SELECT s.store_code, s.name, s.zone_code, " + base_cols + ", "
                "rv.reviewed_by, rv.reviewed_at, rv.note AS review_note, "
                "(rv.reviewed_at IS NOT NULL AND COUNT(x.id) FILTER (WHERE x.status='draft') = 0 "
                " AND COALESCE(MAX(x.submitted_at) <= rv.reviewed_at, true)) AS reviewed_ok "
                "FROM survey_stores s LEFT JOIN survey_submissions x ON x.store_code=s.store_code AND x.round_id=%s "
                "LEFT JOIN survey_store_reviews rv ON rv.round_id=%s AND rv.store_code=s.store_code "
                "WHERE s.in_scope GROUP BY s.store_code, s.name, s.zone_code, rv.reviewed_by, rv.reviewed_at, rv.note ORDER BY s.store_code",
                (round_id, round_id))
            return cur.fetchall()
        rows = _safe(cur, with_review, None)
        if rows is not None:
            return rows
        cur.execute(
            "SELECT s.store_code, s.name, s.zone_code, " + base_cols +
            "FROM survey_stores s LEFT JOIN survey_submissions x ON x.store_code=s.store_code AND x.round_id=%s "
            "WHERE s.in_scope GROUP BY s.store_code, s.name, s.zone_code ORDER BY s.store_code",
            (round_id,),
        )
        return cur.fetchall()


@app.get("/hq/stores/{store_code}")
def hq_store(store_code: str, round_id: int, u=Depends(hq_user)):
    with db() as cur:
        cur.execute("SELECT store_code, name, zone_code FROM survey_stores WHERE store_code=%s", (store_code,))
        st = cur.fetchone()
        if not st:
            raise HTTPException(404, "ไม่พบสาขา")
        sq_col, sq_join = _seq_sql(cur)
        cur.execute(
            "SELECT x.id, x.pos_no, x.asset_type, x.has_device, x.serial_confirmed AS serial, x.serial_source, x.photo_url, "
            "x.remark, x.match_result, x.matched_asset_id, r.asset_code, " + sq_col + ", x.status, x.counted_by, x.submitted_at, "
            "x.verified_by, x.verified_at, x.hq_note, to_jsonb(x) -> 'match_detail' AS match_detail FROM survey_submissions x "
            "LEFT JOIN survey_register_v r ON r.asset_id = x.matched_asset_id " + sq_join +
            "WHERE x.round_id=%s AND x.store_code=%s ORDER BY x.pos_no, array_position(%s::text[], x.asset_type)",
            (round_id, store_code, ASSET_TYPES),
        )
        return {"store": st, "items": cur.fetchall()}


_ITEM_FILTERS = {
    "match": "x.has_device AND x.match_result='match'",
    "notreg": "x.has_device AND x.match_result='not_in_register' AND COALESCE(to_jsonb(x)->'match_detail'->>'reason','') <> 'written_off'",
    "wo": "x.has_device AND x.match_result='not_in_register' AND COALESCE(to_jsonb(x)->'match_detail'->>'reason','') = 'written_off'",
    "branch": "x.has_device AND x.match_result='branch_mismatch'",
    "dup": "x.has_device AND x.match_result='duplicate'",
    "pending": "x.has_device AND x.match_result='pending' AND x.status<>'draft'",
    "nodev": "x.has_device=false AND x.status<>'draft'",
}


@app.get("/hq/items")
def hq_items(round_id: int, result: str, u=Depends(hq_user)):
    """รายการอุปกรณ์ทุกสาขาที่ผลจับคู่ตรงกับ result (ใช้กับกริดสรุปผลจับคู่ใน Dashboard)"""
    cond = _ITEM_FILTERS.get(result)
    if not cond:
        raise HTTPException(400, "result ไม่ถูกต้อง")
    with db() as cur:
        sq_col, sq_join = _seq_sql(cur)
        cur.execute(
            "SELECT x.id, x.store_code, s.name AS store_name, s.zone_code, x.pos_no, x.asset_type, x.has_device, x.serial_confirmed AS serial, "
            "x.serial_source, x.photo_url, x.remark, x.match_result, x.matched_asset_id, r.asset_code, " + sq_col + ", x.status, x.counted_by, x.submitted_at, "
            "x.verified_by, x.verified_at, x.hq_note, to_jsonb(x) -> 'match_detail' AS match_detail "
            "FROM survey_submissions x JOIN survey_stores s ON s.store_code = x.store_code AND s.in_scope "
            "LEFT JOIN survey_register_v r ON r.asset_id = x.matched_asset_id " + sq_join +
            "WHERE x.round_id=%s AND (" + cond + ") "
            "ORDER BY x.store_code, x.pos_no, array_position(%s::text[], x.asset_type) LIMIT 1500",
            (round_id, ASSET_TYPES),
        )
        return cur.fetchall()


@app.get("/hq/issues")
def hq_issues(round_id: int, u=Depends(hq_user)):
    with db() as cur:
        cur.execute(
            "SELECT x.id, x.store_code, s.name, x.pos_no, x.asset_type, x.serial_confirmed AS serial, x.match_result, x.status "
            "FROM survey_submissions x JOIN survey_stores s USING (store_code) "
            "WHERE x.round_id=%s AND (x.match_result IN ('branch_mismatch','not_in_register','duplicate')) "
            "ORDER BY x.match_result, x.store_code, x.pos_no",
            (round_id,),
        )
        return cur.fetchall()


class SerialIn(BaseModel):
    serial: str = Field(..., min_length=3, max_length=60)


@app.put("/hq/submissions/{sub_id}/serial")
def hq_set_serial(sub_id: int, body: SerialIn, u=Depends(hq_editor)):
    serial = clean_serial(body.serial)
    with db() as cur:
        cur.execute("SELECT id, store_code, has_device FROM survey_submissions WHERE id=%s FOR UPDATE", (sub_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404)
        if not row["has_device"]:
            raise HTTPException(409, "รายการนี้สาขาแจ้งว่าไม่มีอุปกรณ์")
        set_serial(cur, sub_id, serial, "hq")
        result = run_match(cur, sub_id)
        audit(cur, u["email"], "hq_set_serial", row["store_code"], {"id": sub_id, "serial": serial, "match": result})
    return {"ok": True, "match_result": result}


class LinkIn(BaseModel):
    asset_id: int


@app.delete("/hq/submissions/{sub_id}")
def hq_delete_submission(sub_id: int, u=Depends(hq_editor)):
    """HQ ลบรายการที่ซ้ำ/ส่งผิด (ลบถาวร บันทึกรายละเอียดไว้ใน audit log)"""
    with db() as cur:
        cur.execute("SELECT id, round_id, store_code, pos_no, asset_type, serial_confirmed, photo_url, status FROM survey_submissions WHERE id=%s", (sub_id,))
        r = cur.fetchone()
        if not r:
            raise HTTPException(404, "ไม่พบรายการ")
        cur.execute("DELETE FROM survey_submissions WHERE id=%s", (sub_id,))
        audit(cur, u["email"], "delete_item", r["store_code"], {"round": r["round_id"], "id": sub_id, "pos": r["pos_no"], "type": r["asset_type"], "serial": r["serial_confirmed"], "photo": r["photo_url"], "status": r["status"]})
    return {"ok": True}


@app.delete("/hq/stores/{store_code}/pos/{pos_no}")
def hq_delete_pos(store_code: str, pos_no: int, round_id: int, u=Depends(hq_editor)):
    """HQ ลบเครื่อง POS ทั้งชุด (กรณีสาขากรอกซ้ำทั้งชุด) — ต้องเหลืออย่างน้อย 1 ชุด"""
    with db() as cur:
        cur.execute("SELECT COUNT(DISTINCT pos_no) AS n FROM survey_submissions WHERE round_id=%s AND store_code=%s", (round_id, store_code))
        if cur.fetchone()["n"] <= 1:
            raise HTTPException(400, "สาขานี้เหลือชุดเดียว ลบไม่ได้")
        cur.execute("SELECT id, asset_type, serial_confirmed, photo_url FROM survey_submissions WHERE round_id=%s AND store_code=%s AND pos_no=%s", (round_id, store_code, pos_no))
        rows = cur.fetchall()
        if not rows:
            raise HTTPException(404, "ไม่พบชุดนี้")
        cur.execute("DELETE FROM survey_submissions WHERE round_id=%s AND store_code=%s AND pos_no=%s", (round_id, store_code, pos_no))
        audit(cur, u["email"], "delete_pos", store_code, {"round": round_id, "pos": pos_no, "items": [{"type": x["asset_type"], "serial": x["serial_confirmed"], "photo": x["photo_url"]} for x in rows]})
    return {"ok": True, "deleted": len(rows)}


@app.post("/hq/submissions/{sub_id}/link")
def hq_link(sub_id: int, body: LinkIn, u=Depends(hq_editor)):
    """HQ ยืนยันว่า Serial ที่สาขาพิมพ์ (ที่ต่างจาก Register เล็กน้อย) คือเครื่องนี้
    เก็บคู่ไว้เรียนรู้ (ไม่แก้ assets และไม่แก้ Serial ที่สาขาพิมพ์ — เก็บหลักฐานเดิมไว้)"""
    with db() as cur:
        cur.execute("SELECT id, store_code, has_device, serial_norm FROM survey_submissions WHERE id=%s FOR UPDATE", (sub_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404)
        if not row["has_device"] or not row["serial_norm"]:
            raise HTTPException(409, "รายการนี้ยังไม่มี Serial ให้จับคู่")
        cur.execute("SELECT asset_id, asset_code FROM survey_register_v WHERE asset_id=%s", (body.asset_id,))
        reg = cur.fetchone()
        if not reg:
            raise HTTPException(404, "ไม่พบเครื่องนี้ใน Register")
        try:
            cur.execute("SAVEPOINT lk")
            cur.execute(
                "INSERT INTO survey_serial_confirmations (serial_norm, asset_id, confirmed_by) VALUES (%s,%s,%s) "
                "ON CONFLICT (serial_norm, asset_id) DO NOTHING", (row["serial_norm"], body.asset_id, u["email"]))
            cur.execute("RELEASE SAVEPOINT lk")
        except psycopg2.errors.UndefinedTable:
            cur.execute("ROLLBACK TO SAVEPOINT lk")
            raise HTTPException(503, "ยังไม่ได้รัน migration_007 (ตาราง survey_serial_confirmations)")
        result = run_match(cur, sub_id)
        audit(cur, u["email"], "hq_link_serial", row["store_code"], {"id": sub_id, "asset_id": body.asset_id, "asset_code": reg["asset_code"], "match": result})
    return {"ok": True, "match_result": result, "asset_code": reg["asset_code"]}


@app.post("/hq/submissions/{sub_id}/verify")
def hq_verify(sub_id: int, u=Depends(hq_editor)):
    with db() as cur:
        cur.execute("SELECT id, store_code, status, has_device, serial_confirmed FROM survey_submissions WHERE id=%s FOR UPDATE", (sub_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404)
        if row["status"] != "submitted":
            raise HTTPException(409, "ตรวจได้เฉพาะรายการที่สาขาส่งแล้ว")
        if row["has_device"] and not row["serial_confirmed"]:
            raise HTTPException(409, "ต้องพิมพ์ Serial จากรูปก่อนจึงกดตรวจแล้วได้")
        cur.execute("UPDATE survey_submissions SET status='verified', verified_by=%s, verified_at=now(), updated_at=now() WHERE id=%s",
                    (u["email"], sub_id))
        audit(cur, u["email"], "verify", row["store_code"], {"id": sub_id})
    return {"ok": True}


class ReturnIn(BaseModel):
    hq_note: str = Field(..., min_length=3, max_length=500)


@app.post("/hq/submissions/{sub_id}/return")
def hq_return(sub_id: int, body: ReturnIn, u=Depends(hq_editor)):
    with db() as cur:
        cur.execute("SELECT id, store_code, status FROM survey_submissions WHERE id=%s FOR UPDATE", (sub_id,))
        row = cur.fetchone()
        if not row:
            raise HTTPException(404)
        if row["status"] not in ("submitted", "verified"):
            raise HTTPException(409, "ส่งกลับได้เฉพาะรายการที่ส่งแล้ว")
        cur.execute("UPDATE survey_submissions SET status='returned', hq_note=%s, verified_by=NULL, verified_at=NULL, "
                    "updated_at=now() WHERE id=%s", (body.hq_note, sub_id))
        audit(cur, u["email"], "return", row["store_code"], {"id": sub_id, "note": body.hq_note})
    return {"ok": True}


@app.get("/hq/export")
def hq_export(round_id: int, match: str = "", zone: str = "", u=Depends(hq_user)):
    """Export Excel ทั้งรอบ — match = รายการคั่น , ของ _ITEM_FILTERS (เช่น branch,notreg); ว่าง = ทั้งหมด; zone = เขต (ว่าง = ทุกเขต)"""
    from openpyxl import Workbook

    keys = [k.strip() for k in match.split(",") if k.strip()]
    for k in keys:
        if k not in _ITEM_FILTERS:
            raise HTTPException(400, "match ไม่ถูกต้อง: " + k)
    cond = " OR ".join("(" + _ITEM_FILTERS[k] + ")" for k in keys) if keys else "TRUE"
    params = [round_id]
    zone_sql = ""
    if zone:
        zone_sql = " AND COALESCE(s.zone_code,'') = %s"
        params.append("" if zone == "__none__" else zone)
    params.append(ASSET_TYPES)
    with db() as cur:
        sq_col, sq_join = _seq_sql(cur)
        cur.execute(
            "SELECT x.store_code, s.name, s.zone_code, x.pos_no, x.asset_type, x.has_device, x.serial_confirmed, x.serial_source, "
            "x.match_result, to_jsonb(x)->'match_detail'->>'reason' AS match_reason, "
            "to_jsonb(x)->'match_detail'->>'master_store' AS master_store, ms.name AS master_store_name, "
            "r.asset_code, " + sq_col + ", x.status, x.counted_by, x.submitted_at, x.photo_url, x.remark, x.hq_note "
            "FROM survey_submissions x JOIN survey_stores s USING (store_code) "
            "LEFT JOIN survey_stores ms ON ms.store_code = to_jsonb(x)->'match_detail'->>'master_store' "
            "LEFT JOIN survey_register_v r ON r.asset_id = x.matched_asset_id " + sq_join +
            "WHERE x.round_id=%s" + zone_sql + " AND (" + cond + ") "
            "ORDER BY x.store_code, x.pos_no, array_position(%s::text[], x.asset_type)",
            tuple(params),
        )
        rows = cur.fetchall()
    from zoneinfo import ZoneInfo
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    TYPE_TH = {"all_in_one": "All in One", "scanner": "Scanner", "printer_tm80": "Printer TM-80", "cash_drawer": "Cash Drawer", "ups": "UPS"}
    MATCH_TH = {"match": "ตรงทะเบียน", "not_in_register": "ไม่พบในทะเบียน", "branch_mismatch": "ผิดสาขา", "duplicate": "Serial ซ้ำ", "pending": "รอ Serial / ยังไม่จับคู่"}
    REASON_TH = {"written_off": "ตัดจำหน่ายแล้ว (T)", "in_stock": "อยู่ในคลัง", "learned": "HQ ยืนยันแล้ว", "branch_mismatch": "ผิดสาขา", "duplicate": "Serial ซ้ำ", "not_in_register": "ไม่พบในทะเบียน"}
    STATUS_TH = {"draft": "กำลังกรอก", "submitted": "ส่งแล้ว", "verified": "ตรวจแล้ว", "returned": "รอเช็คอีกรอบ"}
    FILTER_TH = {"match": "ตรงทะเบียน", "notreg": "ไม่พบในทะเบียน", "wo": "ตัดจำหน่ายแล้ว (T)", "branch": "ผิดสาขา", "dup": "Serial ซ้ำ", "pending": "รอ Serial", "nodev": "ไม่มีอุปกรณ์"}

    RED, GREY = "C8102E", "F5F5F7"
    arial = lambda sz, b=False, color="222222": Font(name="Arial", size=sz, bold=b, color=color)
    side = Side(style="thin", color="D0D0D5")
    border = Border(left=side, right=side, top=side, bottom=side)

    head = ["Store", "Store Name", "Zone", "POS", "Type", "Serial No.", "Match", "Reason", "Asset Code", "Register Store", "Register Store Name",
            "Has Device", "Serial By", "Status", "Counted By", "Submitted At", "Photo", "Remark", "HQ Note"]
    widths = [14, 30, 9, 7, 16, 22, 20, 20, 28, 14, 28, 11, 11, 16, 20, 18, 14, 24, 24]
    ncol = len(head)

    wb = Workbook()
    ws = wb.active
    ws.title = "Report"
    ws.sheet_view.showGridLines = False
    ws["A1"], ws["B1"] = "BATA", "THAILAND"
    ws["A1"].font, ws["B1"].font = arial(18, True, "AB0D27"), arial(11, True, "444444")
    ws["A1"].alignment = ws["B1"].alignment = Alignment(horizontal="left", vertical="center")
    ws.row_dimensions[1].height = 26
    ws["A2"] = "Store Asset Survey — Round %s Report" % round_id
    ws["A2"].font = arial(11, True, "333333")
    ws["A2"].alignment = Alignment(horizontal="left", vertical="center")
    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=ncol)
    for c in range(1, ncol + 1):
        ws.cell(row=3, column=c).fill = PatternFill("solid", fgColor=RED)
    ws.row_dimensions[3].height = 4
    nstores = len({r["store_code"] for r in rows})
    meta = [("Filter", ", ".join(FILTER_TH[k] for k in keys) if keys else "ทุกรายการ"),
            ("Zone", ("ไม่ระบุเขต" if zone == "__none__" else zone) if zone else "ทุกเขต"),
            ("Exported At", datetime.datetime.now(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d %H:%M")),
            ("Exported By", u["email"]),
            ("Total Items", "%d รายการ · %d สาขา" % (len(rows), nstores))]
    for i, (k, v) in enumerate(meta):
        r = 4 + i
        ws.cell(row=r, column=1, value=k).font = arial(9, True, "777777")
        ws.cell(row=r, column=2, value=v).font = arial(9, False, "333333")
        ws.merge_cells(start_row=r, start_column=2, end_row=r, end_column=ncol)
    hr = 4 + len(meta) + 1
    for c, h in enumerate(head, 1):
        cell = ws.cell(row=hr, column=c, value=h)
        cell.font = arial(10, True, "FFFFFF")
        cell.fill = PatternFill("solid", fgColor=RED)
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border
    ws.row_dimensions[hr].height = 22
    for i, r in enumerate(rows):
        reg_ok = r["match_result"] in ("branch_mismatch", "match") and r["master_store"]
        vals = [
            r["store_code"], r["name"], r["zone_code"] or "", r["pos_no"], TYPE_TH.get(r["asset_type"], r["asset_type"]),
            r["serial_confirmed"] or "-" if r["has_device"] else "ไม่มีอุปกรณ์",
            MATCH_TH.get(r["match_result"], r["match_result"]) if r["has_device"] else "-",
            REASON_TH.get(r["match_reason"], "") if r["has_device"] else "",
            (r["asset_code"] or "") + ("SEQ" + r["asset_seq"] if r["asset_code"] and r["asset_seq"] else ""),
            r["master_store"] if reg_ok else "", r["master_store_name"] if reg_ok else "",
            "Y" if r["has_device"] else "N", {"store": "สาขา", "hq": "HQ"}.get(r["serial_source"], r["serial_source"] or ""),
            STATUS_TH.get(r["status"], r["status"]), r["counted_by"] or "",
            r["submitted_at"].astimezone(ZoneInfo("Asia/Bangkok")).strftime("%Y-%m-%d %H:%M") if r["submitted_at"] else "",
            "", r["remark"] or "", r["hq_note"] or "",
        ]
        row = hr + 1 + i
        for c, v in enumerate(vals, 1):
            cell = ws.cell(row=row, column=c, value=v)
            cell.font = arial(10)
            cell.alignment = Alignment(horizontal="left", vertical="center")
            cell.border = border
            if i % 2:
                cell.fill = PatternFill("solid", fgColor=GREY)
        if r["photo_url"]:
            pc = ws.cell(row=row, column=17, value="เปิดรูป")
            pc.hyperlink = r["photo_url"]
            pc.font = Font(name="Arial", size=10, color="1D4ED8", underline="single")
    for c, w in enumerate(widths, 1):
        ws.column_dimensions[get_column_letter(c)].width = w
    last = hr + len(rows)
    ws.freeze_panes = ws.cell(row=hr + 1, column=1)
    ws.auto_filter.ref = "A%d:%s%d" % (hr, get_column_letter(ncol), max(last, hr + 1))
    sig = last + 3
    sline = "ลงชื่อ ..................................... วันที่ .................."
    ws.cell(row=sig, column=1, value=sline).font = arial(9, False, "000000")
    ws.cell(row=sig, column=5, value=sline).font = arial(9, False, "000000")
    ws.cell(row=sig + 1, column=1, value="ผู้จัดทำ / Prepared by").font = arial(9, False, "777777")
    ws.cell(row=sig + 1, column=5, value="ผู้อนุมัติ / Approved by").font = arial(9, False, "777777")
    ws.page_setup.orientation = "landscape"
    ws.page_setup.paperSize = ws.PAPERSIZE_A4
    ws.page_setup.fitToWidth, ws.page_setup.fitToHeight = 1, 0
    ws.sheet_properties.pageSetUpPr.fitToPage = True
    ws.print_title_rows = "%d:%d" % (hr, hr)
    ws.oddFooter.center.text = "Page &P / &N"
    buf = io.BytesIO()
    wb.save(buf)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="store_survey_round_{round_id}.xlsx"'},
    )
