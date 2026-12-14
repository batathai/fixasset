# CLAUDE.md

คู่มือสำหรับ Claude (หรือ AI/นักพัฒนาคนอื่น) ที่จะเข้ามาแก้ไขโค้ดใน repo นี้ อ่านไฟล์นี้ก่อนเริ่มแก้ไขทุกครั้ง

---

## 1. ภาพรวมโปรเจกต์

**Bata Fixed Asset Audit System** — ระบบตรวจนับสินทรัพย์ถาวร (fixed asset) ของ Bata Thailand

ใช้แก้ปัญหาการตรวจนับสินทรัพย์ (คอมพิวเตอร์, อุปกรณ์, เฟอร์นิเจอร์ ฯลฯ) ตามสาขาต่างๆ ที่แต่เดิมทำด้วยกระดาษ/Excel โดยให้ทีม audit ใช้เครื่องสแกนบาร์โค้ด (Urovo) หรือคีย์บอร์ดกรอกรหัสสินทรัพย์ทีละชิ้นที่หน้างาน แล้วระบบจะ:

- เทียบกับ "master data" ของสินทรัพย์ที่ HQ import เข้ามา ว่า **พบ (matched)**, **serial ไม่ตรง (serial mismatch)**, หรือ **ไม่รู้จัก (unmatched)**
- ส่งผลขึ้น HQ Dashboard แบบเกือบ realtime ให้ผู้ดูแลส่วนกลางติดตามความคืบหน้าทุกสาขา ตรวจสอบ/อนุมัติ/ส่งกลับแก้ไข และ export รายงาน Excel ที่มีตราสินค้า (branded) ได้

ระบบมี 3 ฝั่งผู้ใช้งานหลัก: **พนักงานสาขา/ทีม audit** (ใช้ `index.html` สแกนของจริงตามสาขาร้านค้า), **พนักงาน Office** (ใช้ `office.html` สแกนของใน office พร้อมระบุแผนก+ผู้รับผิดชอบ), และ **admin ที่ HQ** (ใช้ `dashboard.html` ดูภาพรวม จัดการ asset และจัดการรายชื่อพนักงาน)

---

## 2. สถานะปัจจุบัน

- เวอร์ชัน backend ปัจจุบัน (ตาม `main.py`): **1.2.0**
- ระบบใช้งานจริงอยู่แล้ว (production) มี login จริง มี asset master import จริง ไม่ใช่ prototype
- คอมมิตล่าสุดใน repo นี้ (branch `main`): **2026-12-11** (ดู `git log`)
- **2026-07-21 — Office Asset Scan (เวอร์ชันแรก):** หน้าใหม่ `office.html` (clone จาก `index.html`) + คอลัมน์ `department` แบบ free text
- **2026-07-22/23 — Office Asset Scan v2 + ระบบพนักงาน (เพิ่มเข้ามาวันนี้ — ดู section 8 รายละเอียดเต็ม):**
  - เปลี่ยนช่องแผนกใน `office.html` จาก free text → `<select>` แบบ fixed list 11 แผนก (กัน typo)
  - เพิ่มตาราง `employees` (import จากไฟล์ Excel HR, 84 คน) + หน้าจัดการพนักงานใน `dashboard.html` (เมนู "พนักงาน" — list/search/filter/import/deactivate)
  - เพิ่ม dropdown ที่ 2 "มอบหมายให้พนักงาน" ใน `office.html` — เลือกแผนกก่อน ระบบดึงรายชื่อพนักงานเฉพาะแผนกนั้นมาให้เลือก ครอบคลุมทั้งการ์ด matched, serial-check, และ unmatched
  - **แก้บั๊กใหญ่ที่เจอระหว่างทาง:** `assets.department` (และคอลัมน์ที่เกี่ยวข้องใน `scan_logs`/`unmatched_assets`) ที่ระบุไว้ใน entry 2026-07-21 ว่าจะเพิ่ม **ไม่เคยถูกรันจริงในฐานข้อมูล Production** ทำให้ `/hq/assets` (และทุก endpoint ที่ query `a.department`) พัง 500 error มานานโดยไม่มีใครรู้ตัว — อาการที่เห็นคือ browser แจ้ง "CORS error" (เข้าใจผิดได้ง่ายมาก เพราะ FastAPI/Starlette ตอบ unhandled exception เป็น generic `text/plain "Internal Server Error"` ที่ไม่มี CORS header ติดมา) สาเหตุจริงคือ column ไม่มีอยู่ ไม่ใช่ CORS — แก้แล้วโดยรัน migration ที่ค้างไว้จริงๆ ใน Neon (ดู section 6 ข้อ 11 เรื่องวิธี debug อาการนี้)
  - เพิ่ม CORS origin สำหรับทดสอบผ่าน local server (`localhost:8000`, `:5500`, `:3000`)
- **2026-11-05 — UI Redesign (เฉพาะหน้าตา ไม่แตะ logic/backend/DB) — ดู section 8 รายละเอียดเต็ม:**
  - `dashboard.html` ออกแบบใหม่ทั้งหน้า (UI v3): sidebar สีกรมท่า, IBM Plex Sans Thai, หน้าแรกเปลี่ยนชื่อจาก "Overview" เป็น **"Dashboard"** ที่มี KPI 6 ใบ + "สิ่งที่ต้องดูแล" + วงแหวนความคืบหน้า + สาขาที่เหลือมากที่สุด (ตัวเลขทั้งหมดคำนวณจากข้อมูลจริง ไม่มีข้อมูลจำลอง)
  - แบรนด์ในหน้าเว็บเปลี่ยนจาก "Bata Audit" เป็น **"Bata Fix Asset"**
  - หน้า Login ของทั้ง 3 หน้า (`index.html`, `office.html`, `dashboard.html`) ใช้ภาพพนักงานสแกนสินทรัพย์ (`login_scan.gif`) + จุดสถานะการเชื่อมต่อ API เขียว/แดง
  - Workflow ที่ใช้ตลอดรอบนี้: ทำบน branch `staging` ก่อน → ผู้ใช้สั่ง "merge เข้า main" → fast-forward `main` → fetch กลับมาเทียบ md5 ทุกครั้ง
- **2026-11-12 — Write off / ย้าย Location / Dashboard v4 (ผู้ใช้ทดสอบจริงแล้วใช้ได้) — ดูข้อ 6.16–6.18 และ section 8:**
  - **Write off asset ที่ยังไม่เคยสแกน:** `POST /hq/assets/{id}/write-off` + คอลัมน์ `assets.write_off_*` (เดิมกด Save แล้วขึ้น toast "รอเชื่อม POST /scans")
  - **ย้าย Location โดย HQ:** `PATCH /hq/assets/{id}/location` + `assets.location_override` — แก้บั๊กที่ช่อง Location ไม่เคยถูก save; กรณี master ถูกแล้วแต่สแกนที่สาขาอื่น (เช่น `MAC022014070001SEQ005`, `MAC022014110001SEQ002`) drawer เตือนแล้วกด Save เพื่อย้ายตาม master
  - **Dashboard v4:** sidebar ไอคอนล้วน, แถบ % ใต้ KPI, การ์ดแผนกไม่ตรง, ภาพรวมสาขาและทีม, แนวโน้มสแกน 7 วัน
  - Migration ที่รันใน Neon แล้ว: `migration_asset_writeoff.sql`, `migration_asset_location_override.sql`
  - Workflow: staging → ผู้ใช้สั่ง "merge เข้า main" → fast-forward → เทียบ md5 (มี PR #1 "Staging" ที่ผู้ใช้เปิดไว้ถูกปิดเป็น merged)
- **2026-11-17 — ตรวจข้อมูลถือครอง/Serial เทียบ ERP (ไม่แตะโค้ด `main.py`/`dashboard.html`/schema — แก้ข้อมูลใน Neon ด้วย SQL เท่านั้น) — ดูข้อ 6.27–6.30:** วินิจฉัยชิปแดงในหน้า "พนักงาน", เทียบ master กับรายงาน ERP `Asset Com01(A) Y2020 - 2026.xls`, เติม Serial ล็อต Dell Pro14 ธ.ค. 2025 ครบ 20 เครื่อง, สรุป COM01 ที่ยังไม่มี Serial 214 แถว — **รอฝ่ายบัญชีอัปเดตข้อมูลจาก ERP** (สถานะ T/D/M, Serial, รายการหลัง 26 มิ.ย. 2026) แล้วค่อยทำต่อ
- **2026-11-21 — Store Scan (`index.html`) ออกแบบใหม่ + แก้ตัวเลขไม่ตรง + Header กลาง (ไม่แตะ `main.py`/schema/DB) — ดูข้อ 6.35–6.36**
- **2026-12-10 — Store Scan ระบุจำนวน (Qty) + ตัด Master อัตโนมัติ + แก้ "ไม่มีรหัส" ส่งถึง HQ — ดูข้อ 6.52–6.53** (แตะ `main.py`/schema: `scan_logs.scanned_qty`, `qty_confirmed`, `auto_from_scan_id`; migration รันใน Neon แล้ว)
- **2026-12-11 — หน้า Employee เพิ่มปุ่ม Export (Excel 2 ชีต / CSV) — ดูข้อ 6.56** (ฝั่ง client เท่านั้น)
- **ยังไม่ได้แก้ (ทราบปัญหาแล้ว แต่ยังไม่ทำ):** auth session เก็บใน memory ของ backend (ดูหัวข้อ 6)

> ⚠️ **สำคัญ:** `docs/` เหลือแค่ไฟล์ที่ตรงกับโค้ดจริง (`database.md`, `changelog.md`) — ถ้าไม่แน่ใจเรื่อง endpoint ให้ตรวจกับ `main.py` เสมอ

---

## 3. โครงสร้างไฟล์/โฟลเดอร์หลัก

```
/
├── main.py                          # Backend ทั้งหมด (FastAPI, ไฟล์เดียว) deploy บน Railway
├── requirements.txt                  # Python dependencies ของ backend
├── Procfile                          # คำสั่ง start ของ Railway/Heroku-style (uvicorn)
├── railway.toml                      # Railway build/deploy config (Nixpacks)
├── index.html                        # Frontend: แอพสแกนหน้าสาขาร้านค้า (static) host บน GitHub Pages
├── office.html                       # Frontend: แอพสแกนของในออฟฟิศ (static) — clone จาก index.html + ระบบแผนก/พนักงาน (ดูข้อ 6.9)
├── dashboard.html                    # Frontend: HQ Dashboard (static) — asset + พนักงาน host บน GitHub Pages
├── migration_employees.sql           # Migration: ตาราง employees, employee_import_batches + คอลัมน์ assigned_employee_id/name ใน scan_logs — รันแล้ว
├── migration_unmatched_employee.sql  # Migration: คอลัมน์ assigned_employee_id/name ใน unmatched_assets — รันแล้ว
├── migration_department_codes.sql    # Migration: แปลงชื่อแผนกเดิม → รหัสแผนกใหม่ 12 ค่า (scan_logs, unmatched_assets, employees) — รันแล้ว 2026-11-09
├── migration_asset_writeoff.sql      # Migration: คอลัมน์ write_off_reason/write_off_remark/written_off_by/written_off_at ใน assets — รันแล้วใน Neon 2026-11-12 (ตรวจครบ 4 คอลัมน์)
├── migration_asset_location_override.sql # Migration: assets.location_override (HQ ย้าย location) — รันแล้วใน Neon 2026-11-12 (ถ้าตั้ง DB ใหม่ต้องรันก่อน deploy main.py ไม่งั้น GET /hq/assets 500)
├── migration_employee_holdings.sql   # Migration: ตาราง employee_holdings (พนักงานควรถืออุปกรณ์อะไร) — ยังไม่ได้รันใน Neon (ดูข้อ 6.21)
├── CNAME                              # Custom domain ของ GitHub Pages: fixasset.batathai.com
├── version.json                       # เลขเวอร์ชันหน้าเว็บ ({"v":"YYYY-MM-DD.N"}) ให้หน้าเว็บเช็กเองว่าค้างหน้าเก่าไหม — ต้องตรงกับ APP_VERSION ใน index/office/dashboard.html ทุกครั้งที่ deploy (ข้อ 6.51)
├── assets/bata_logo_white.png          # โลโก้ Bata สีขาว (พื้นโปร่งใส 420×106 ตัดขอบจากไฟล์ทางการที่ผู้ใช้ส่งมา) — ใช้ใน Header ของ `index.html`; ห้ามวาดโลโก้ใหม่ด้วยฟอนต์/CSS
├── login_scan.webp                    # ภาพเคลื่อนไหวแบบนุ่ม (72 เฟรม ~37ms, พื้นโปร่งใส) พนักงานสแกนสินทรัพย์ — ใช้ในหน้า Login ทั้ง 3 หน้า
├── login_scan.gif                     # ไฟล์ต้นฉบับ 9 เฟรม (กระตุก) — เก็บไว้เป็น fallback ของ <picture> สำหรับเบราว์เซอร์ที่ไม่รองรับ WebP
├── login_scan_still.png               # เฟรมนิ่งของ GIF — ใช้แทนเมื่อเครื่องตั้ง prefers-reduced-motion
├── bata_logo.png                      # โลโก้ที่ใช้ในหน้าเว็บ
├── CHANGES_README.md                  # สรุปแก้ไข "6 ข้อ" จากรอบก่อนหน้า (ยังไม่ถูกรวมเข้า docs/changelog.md อย่างเป็นทางการ)
└── docs/
    ├── database.md        # Schema ฐานข้อมูลจริง + ประวัติการแก้ schema
    └── changelog.md       # ประวัติการพัฒนาระบบตั้งแต่ v0.1–v0.8
```

> **หมายเหตุ (2026-07-23):** `seed_users.py`, `migration_scan_delete_log.sql`, และ `migration_office_department.sql` ถูกลบออกจาก repo แล้ว เพราะเป็นสคริปต์/migration ที่รันเสร็จสิ้นไปแล้วจริงในฐานข้อมูล Production ไม่มีโค้ดส่วนไหนอ้างอิง/รันไฟล์เหล่านี้ตอน runtime — **เนื้อหาเต็มถูกเก็บสำรองไว้ใน Section 9 (Archive) ของไฟล์นี้แล้ว** ถ้าต้อง setup ฐานข้อมูลใหม่ตั้งแต่ต้นในอนาคต ให้คัดลอกจาก Section 9 ไปใช้

**ไม่มีโฟลเดอร์ `src/`, ไม่มี build step, ไม่มี package.json** — ทั้งหมดเป็นไฟล์ static/สคริปต์เดี่ยวๆ ตามเจตนาการออกแบบ (ดูข้อ 5)

---

## 4. Tech Stack

**Backend**
- Python + **FastAPI** (`main.py` ไฟล์เดียว ไม่มีการแยก router/module)
- **psycopg2** เชื่อมต่อ Postgres โดยตรง (ไม่มี ORM)
- Deploy บน **Railway** (Nixpacks, auto-deploy ทุกครั้งที่ push ขึ้น branch `main`)
- Auth: token แบบสุ่ม (`secrets.token_hex`) เก็บใน dict ในหน่วยความจำ (`sessions = {}`) — **ไม่ใช่ JWT** และไม่ persist
- Password hash: SHA-256 ธรรมดา (ไม่ใช่ bcrypt/argon2)
- Excel: `openpyxl` (อ่าน .xlsx + สร้างไฟล์ export ที่มีสไตล์), `xlrd` (อ่าน .xls เก่า)
- รูปภาพ: อัปโหลดตรงไป **Cloudinary** จาก client (unsigned upload preset `bata_audit`, cloud `dhpwh4io1`) ฝั่ง backend ใช้ signed API สำหรับลบรูปและอัปโหลดรูปจากหน้า HQ

**Database**
- **Postgres บน Neon** (`neon.tech`) — ไม่มี auto-migration ตอน startup ต้องรัน SQL เองผ่าน Neon SQL editor ทุกครั้งที่ schema เปลี่ยน **แล้วต้องเช็คด้วยว่ารันจริงสำเร็จก่อนจะถือว่างานเสร็จ** (ดูเหตุการณ์ 2026-07-23 ใน section 2 — เคยลืมรันจนพังไปหลายวันโดยไม่รู้ตัว)

**Frontend**
- **Vanilla HTML/CSS/JavaScript ล้วน ไม่มี framework** ไม่มี build step, ไฟล์เดียวจบต่อหน้า
- ฟอนต์: Barlow, Barlow Condensed, DM Mono (Google Fonts)
- Input หลักของแอพสแกน: **เครื่องสแกนบาร์โค้ด Urovo (HID keyboard emulation)** ดักจับด้วย `keydown` listener ใน `initUrovoScanner()`
- เก็บ state ฝั่ง client ด้วย `localStorage` (token, session ที่เลือกไว้, offline queue)
- Export ฝั่ง dashboard: `xlsx` (SheetJS) สำหรับ export ง่ายๆ, ส่วน export "branded" ให้ backend สร้างด้วย `openpyxl` ผ่าน `/hq/export/excel`
- Host: **GitHub Pages** ของ repo นี้เอง ผ่าน custom domain `fixasset.batathai.com` (ดูไฟล์ `CNAME`)

---

## 5. เหตุผลการออกแบบสำคัญที่ควรรู้ก่อนแก้โค้ด

1. **Frontend ห้ามต่อฐานข้อมูลตรง** — ทุกการเข้าถึงข้อมูลต้องผ่าน backend API ที่มีการตรวจสอบสิทธิ์ (`Authorization: Bearer <token>`)
2. **รองรับ asset ที่ไม่มีใน master (`unmatched_assets`)** — รับของที่ไม่รู้จักไว้ก่อน แทนที่จะปฏิเสธการสแกน แล้วให้ HQ reconcile ทีหลังผ่าน `/hq/unmatched`
3. **แยก `scan_logs` และ serial mismatch** — แยกกรณี asset ที่พบตรงกับ master ออกจากกรณี serial ไม่ตรง
4. **Import batch + soft-delete สำหรับ Undo import** — ทุกแถวที่ import จากไฟล์เดียวกัน tag ด้วย `import_batch_id` เดียวกัน undo คือ set `is_active = false` เท่านั้น — **ทุก query ที่ดึง asset/employee ต้องกรอง `COALESCE(is_active, true) = true` เสมอ**
5. **Map รหัสสถานะจาก Excel ก่อนเข้า DB เสมอ** ผ่าน `_STATUS_CODE_MAP` — ห้ามยัดรหัสดิบเข้า DB
6. **แปลงวันที่จาก Excel ผ่าน `_parse_thai_date_string()` เสมอ**
7. **แก้ไข scan log ที่มีอยู่แล้วต้องใช้ `PATCH /scans` (by qr_key) ไม่ใช่ยิง `POST /scans` ซ้ำ** — เพราะมี guard กันสแกนซ้ำ (409 `already_scanned`)
8. **ลบ scan log ต้องบันทึก audit log ก่อนลบจริงเสมอ** ผ่าน `_record_scan_delete()` เข้าตาราง `scan_delete_logs`
9. **สาขาลบ/แก้ไข scan ได้เฉพาะตอน session ยังไม่ปิด (`status != 'done'`)** — ปิดงานแล้วต้องให้ HQ จัดการแทน
10. **Schema change ทุกครั้งต้อง apply ผ่าน Neon SQL editor เอง** — ไม่มี auto-migration ตอน backend startup **และต้องยืนยันว่ารันสำเร็จจริงก่อนประกาศว่างานเสร็จ**
11. **ทำไมไม่มี framework/build step ฝั่ง frontend** — เลือกความเรียบง่ายในการ deploy แลกกับไฟล์ .html ใหญ่มาก (100KB+) และแก้ยากขึ้นเรื่อยๆ
12. **Employee assignment เก็บแบบ denormalized เหมือน department** — `scan_logs.assigned_employee_id`/`assigned_employee_name` และ `unmatched_assets.assigned_employee_id`/`assigned_employee_name` เก็บเป็น text ตรงๆ ไม่ผูก FK กับ `employees` เพื่อไม่ให้ scan record พังถ้าพนักงานถูกปิดใช้งาน/ลบทีหลัง
13. **แผนกของ Office เป็น fixed list 12 "รหัสแผนก" ตายตัว (แสดงและบันทึกเป็นรหัสล้วน ไม่มีชื่อเต็ม)** — `OFFICE_DEPARTMENTS` ใน `office.html` **และ `dashboard.html` (ต้อง sync มือทั้งสองไฟล์)** ไม่ได้ query จาก DB แบบ dynamic: `500R, 600ML, 630, 640, 640M, 680, 999, 999CM, 999FI, 999HR, 999IA, 999IT` (ชื่อเต็มของแต่ละรหัสไม่ได้เก็บในระบบ: 500R Retail Office, 600ML Multi-Channel, 630 Advertising, 640 Merchandising, 640M Merchandising Department, 680 Warehouse, 999 Administration, 999CM Country Manager Office, 999FI Finance Department (Account), 999HR Human Resources, 999IA Internal Audit, 999IT IT Department) — ถ้าจะเพิ่ม/ลบแผนก ต้องแก้ array นี้ทั้งสองไฟล์ และถ้ามีข้อมูลเดิมที่ใช้ค่าเก่าต้องเขียน migration แปลงค่าใน DB ด้วย

---

## 6. จุดที่ต้องระวัง / Known Issues

1. **Auth session เก็บใน memory (`sessions = {}` ใน `main.py`)** — ถ้า Railway restart/redeploy token ของทุกคนจะหลุดพร้อมกันหมดทันที ผู้ใช้ต้อง login ใหม่ทุกครั้งหลัง deploy — ยังไม่ได้แก้
2. **Password hash เป็น SHA-256 ธรรมดา ไม่มี salt** — ไม่ใช่ bcrypt/argon2
3. **`migration_session_uniqueness.sql` ถูกอ้างถึงใน comment ของ `main.py`** (partial unique index `idx_unique_open_session_per_branch_day`) **แต่ไม่มีไฟล์นี้อยู่จริงใน repo** — น่าจะรันตรงใน Neon แล้วไม่ได้ commit เก็บไว้
4. **ต้องรัน SQL migration ก่อน deploy เสมอเมื่อโค้ดอ้างถึง column/ตารางใหม่ — และต้องยืนยันว่ารันสำเร็จจริง** ไม่งั้นจะเจอ `psycopg2.errors.UndefinedColumn` (เกิดขึ้นจริงกับ `assets.department` ค้างอยู่หลายวันโดยไม่มีใครรู้ตัว เพราะอาการแสดงผลเป็น "CORS error" ที่เข้าใจผิดง่าย — ดูข้อ 11)
5. **`index.html`, `office.html`, `dashboard.html` ใหญ่มาก (100KB+ ต่อไฟล์)** — ไฟล์เดียวรวม HTML/CSS/JS ทั้งหมด ไม่มี build/test process ช่วยตรวจ syntax ก่อน deploy — **ควรรัน `node --check` กับ JS ที่ extract ออกมาจาก `<script>` เสมอก่อน push**
6. **Cloudinary upload preset (`bata_audit`) เป็นแบบ unsigned ฝั่ง client** — ใครก็ตามที่เห็น source code สามารถอัปโหลดเข้า Cloudinary account นี้ได้โดยไม่ผ่าน backend
7. **Excel status/date parsing มีจุดเปราะบาง** — ตรวจสอบผลลัพธ์ preview ก่อน confirm import จริงเสมอ
8. **`office.html` เป็นไฟล์ copy เต็มจาก `index.html` ไม่ได้แชร์โค้ดกัน** — บั๊ก/fix ใน scan logic ของ `index.html` จะไม่ถูกแก้ใน `office.html` โดยอัตโนมัติ ต้องไล่แก้ซ้ำสองที่เอง
9. **ระบบ "User/เจ้าของ asset" ใน Office Scan ทำเสร็จแล้ว (2026-07-22/23)** — เป็น dropdown ที่ 2 ดึงจาก master list จริง (ตาราง `employees`) ตามที่เคยออกแบบคุยไว้ ไม่ใช่ free text แล้ว
10. **เหตุการณ์ push ทับไฟล์ด้วย placeholder/เนื้อหาไม่ครบเคยเกิดซ้ำหลายรอบ (2026-07-21 และซ้ำอีกครั้งใน session 2026-07-22)** — ทั้งสองครั้งเป็นความผิดพลาดตอนเรียก tool push ผ่าน GitHub API (พิมพ์/วางเนื้อหาไม่ครบ หรือพลาดใส่ค่า placeholder แทนเนื้อหาจริง) **แนวทางป้องกัน: หลัง push ทุกครั้งที่แก้ไฟล์สำคัญ (`main.py`, `office.html`, `dashboard.html`) ให้ fetch กลับมาจาก GitHub ทันทีเพื่อ verify ว่าเนื้อหาตรงกับที่ตั้งใจ ก่อนจะถือว่างานเสร็จ** — ควรพิจารณา deploy ผ่าน branch แยก (เช่น `staging`) แล้วค่อย merge เข้า `main` หลังทดสอบแล้วว่าใช้งานได้จริง เพื่อลดความเสี่ยงนี้ในระยะยาว
11. **วิธี debug เวลา browser ฟ้อง "CORS error" ทั้งที่ origin ถูกต้องแล้ว:** อย่าเชื่อข้อความ error ของ browser ทันที — เปิด DevTools → Network tab เช็ค status code จริงของ request ที่ fail ก่อนเสมอ ถ้าเป็น 500 (ไม่ใช่ request ที่ไม่ขึ้นเลย/blocked) แปลว่าเป็น backend exception จริง ไม่ใช่ CORS (Starlette/FastAPI ตอบ unhandled exception เป็น `text/plain "Internal Server Error"` แบบไม่มี CORS header ติดมา ทำให้ browser แจ้งเป็น "Failed to fetch" ที่ดูเหมือน CORS) ให้ไปดู Railway → Deploy Logs หา Python traceback ต่อ
12. **หน้าตา UI ของ `dashboard.html` (v3) — ข้อควรรู้ก่อนแก้:**
   - JS เดิมถูกคงไว้ แก้เพิ่มแบบเฉพาะจุด และ **ทุก element `id` / inline handler เดิมยังอยู่ครบ** (ตรวจด้วยการ diff id/handler ทุกรอบ) — ถ้าจะลบ/เปลี่ยนชื่อ id ต้องไล่ดูโค้ด JS ก่อนเสมอ
   - ชิปสาขา (`#storeChips`, `#storeChipsToggle`) ถูกซ่อนด้วย CSS (`display:none !important`) แต่ยังมีใน DOM เพราะโค้ดเดิมยังเรียกใช้ — ใช้ "สาขาที่ยังเหลือมากที่สุด" หรือช่องค้นหาในส่วน "รายละเอียดรายสาขา" แทน
   - รายการ asset ในหน้า Dashboard แบ่งหน้า (`OVERVIEW_PAGE_SIZE = 50` + ปุ่ม "แสดงเพิ่ม"); เวลาพิมพ์ (`beforeprint`) จะขยายเป็นทุกแถวอัตโนมัติ
   - `renderHomeDashboard()` ถูกเรียกท้าย `renderSummary()` และ `updateUnmatchedBadge()` — คำนิยามตัวเลข: Remaining = total − scanned, Exceptions = missing + damaged + unmatched
   - `_hmSet()` มีแอนิเมชันนับเลขขึ้น (เฉพาะจำนวนเต็ม) และการ์ดมี tilt ตามเมาส์ (เฉพาะอุปกรณ์ที่มี hover) ทั้งสองปิดเองเมื่อตั้ง `prefers-reduced-motion`
13. **หน้า Login ทั้ง 3 หน้า (`index.html`, `office.html`, `dashboard.html`) ไม่ได้แชร์โค้ดกัน** (ต่อยอดจากข้อ 8) — การแก้หน้าตา login หรือฟังก์ชัน `checkApiConnection()` ต้องไล่แก้ซ้ำทั้ง 3 ไฟล์เอง:
   - `checkApiConnection()` เรียก `GET {API}/health` ทุก 30 วินาทีตอนอยู่หน้า login; จุดแดงเป็นปกติเมื่อเปิดไฟล์ผ่าน `file://` (origin `null` โดน CORS)
   - แอพสแกน (`index.html`/`office.html`) ซ่อนภาพ GIF อัตโนมัติเมื่อจอเตี้ยกว่า 640px เพื่อให้ปุ่ม SIGN IN ยังอยู่บนจอเครื่อง Urovo โดยไม่ต้องเลื่อน
   - ถ้าจะเปลี่ยนภาพ ให้ใช้ GIF พื้นโปร่งใส แล้วสร้าง `login_scan.webp` (เติมเฟรมคั่นกลางด้วย optical flow จนได้ ~27fps) + `login_scan_still.png` ให้ตรงกัน; อย่าใช้ภาพที่ตัดพื้นหลังอัตโนมัติ (เคยลองแล้ว ขอบไม่คม)
   - GIF ต้นฉบับมีแค่ 9 เฟรม เฟรมละ 300ms ผู้ใช้ติว่า "กระตุก/เป็นสเต็บ" จึงสร้าง WebP แบบเติมเฟรมแทน (`<picture>` เลือก still → webp → gif ตามลำดับ)

14. **รหัสแผนกกับไฟล์ HR / `employees`:** หน้าพนักงานใน Dashboard และ dropdown แผนกแสดง **รหัส (`department_code`) เป็นหลัก** ถ้าแถวไหนไม่มีรหัสค่อย fallback เป็นชื่อ (`department`); `GET /employees/department/{department}` จับคู่ได้ทั้งรหัสและชื่อ (ไม่สนตัวพิมพ์) — **ไฟล์ HR ที่ import ครั้งถัดไปต้องใช้รหัสใหม่ในช่อง Department Code** (เช่น `640M` ไม่ใช่ `640P`, `680` ไม่ใช่ `68001`, `999CM` แทน `999G`/`999MD`) ไม่งั้นรหัสเก่าจะกลับมา; `assets.department` ใน asset master ว่างทั้งหมด (39,746 แถว ณ 2026-11-09) ถ้า HQ จะ import แผนกของ asset ต้องใช้รหัสใหม่
15. **Sidebar ของ `dashboard.html` ซ่อนอัตโนมัติ (2026-11-09):** บนจอ ≥901px ที่มีเมาส์ (`@media (min-width:901px) and (hover:hover)`) sidebar ถูกซ่อน (`translateX(-102%)`) แล้วเลื่อนเข้าเมื่อเมาส์ไปที่แถบ `.sb-edge` (กว้าง 14px ชิดขอบซ้าย) หรืออยู่บน sidebar เอง เป็น CSS ล้วน ไม่มี JS; จอแคบ/มือถือ/อุปกรณ์สัมผัสยังใช้ layout แถบบนแบบเดิม — ห้ามลบ `<div class="sb-edge">` ใน `#appRoot` (อยู่ก่อน `<nav class="sidebar">` เพราะใช้ sibling selector `~`) — **⚠️ ล้าสมัยตั้งแต่ 2026-11-20 ดูข้อ 6.31**
16. **Write off ของ asset ที่ยังไม่เคยสแกน (2026-11-12):** ทำที่ตัว asset master ผ่าน `POST /hq/assets/{asset_id}/write-off` (เฉพาะ `hq_admin`) — ตั้ง `assets.status='disposed'` + เก็บเหตุผล/remark/ผู้ทำ/เวลาใน `write_off_*` แล้ว asset จะหลุดจาก `/hq/assets` (กรอง `status='active'`) จึงหายจาก Asset Summary และ Total ลด; `migration_asset_writeoff.sql` รันใน Neon แล้ว (2026-11-12) — ถ้าตั้ง DB ใหม่ต้องรันก่อน deploy `main.py` ไม่งั้น endpoint 500; `saveDrawer()` ใน `dashboard.html` ใช้เส้นทางนี้เฉพาะเมื่อ `!a.scanId && status==='disposed'` — asset ที่เคยสแกนแล้วยังใช้ `PATCH /hq/scans/{id}` (condition=`disposed`) เหมือนเดิม; สถานะอื่นของ asset ที่ยังไม่สแกนยังบันทึกไม่ได้ (ต้องรอ `POST /scans` + session); ยังไม่มีปุ่มยกเลิก write off/หน้ารายงาน (ย้อนกลับต้อง `UPDATE assets SET status='active' WHERE id=...` ใน Neon)
17. **ย้าย location ของ asset โดย HQ (2026-11-12):** ช่อง Location ใน drawer เดิมไม่เคยถูกส่งไป save (เป็นข้อความอิสระ หายตอนโหลดใหม่) — ตอนนี้เลือกจาก datalist "รหัส — ชื่อสาขา" แล้วเรียก `PATCH /hq/assets/{id}/location` (แก้ `assets.location_code` + `location_override=true`); `buildStoresFromRealAssets()` จัดกลุ่มตามสาขาของ session ที่สแกนเสมอ **ยกเว้น** asset ที่ `location_override=true` ให้ใช้ `location_code` ใน master แทน; `/hq/assets` ส่ง `location_override` ด้วย จึงต้องรัน `migration_asset_location_override.sql` ก่อน deploy (รันแล้ว 2026-11-12) — กรณี master ถูกอยู่แล้วแต่ asset ถูกสแกนที่สาขาอื่น (เช่น master = 0068000 แต่สแกนใน session Office): drawer จะขึ้นข้อความเตือนใต้ช่อง Location และกด Save เพื่อตั้ง `location_override=true` ให้ Dashboard ใช้ตาม master (`drawerMovePending` ใน `dashboard.html`)
18. **Dashboard v4 (2026-11-12, หน้าตา + การ์ดใหม่):** sidebar เป็นไอคอนล้วน 72px บนจอ ≥901px (ชื่อเมนูอยู่ใน `<span class="nav-text">` + `title`/`aria-label`, กด Enter/Space ได้; มือถือยังเป็นแถบบนมีข้อความ; ยังซ่อนอัตโนมัติตามข้อ 15); หน้า Dashboard เพิ่มแถบ % ใต้ KPI, การ์ด "แผนกไม่ตรง" (นับ `deptMismatch`), แถว "ภาพรวมสาขาและทีม" และ "แนวโน้มการสแกน" (`renderHomeTrend()` นับ `scanned_at` ย้อนหลัง 7 วันเทียบ 7 วันก่อนหน้า จาก `homeScanList` + `unmatchedItems`) — ไม่แตะ backend/DB — **⚠️ ส่วน sidebar ไอคอนล้วนล้าสมัยตั้งแต่ 2026-11-20 ดูข้อ 6.31**
19. **ชื่อ Asset ยาวในตาราง Asset Summary (2026-11-13):** ตัดด้วย `...` ที่ความกว้าง clamp(160px,16vw,320px) (จอ 1400px ≈ 224px, จอ ≥2000px = 320px) (`.as-cell-name` ใน `renderAssetSummary()`) เพื่อให้คอลัมน์สถานะ/เวลาสแกน/Actions เห็นครบโดยไม่ต้องเลื่อนแนวนอน; ชี้เมาส์ที่ชื่อเพื่อดูชื่อเต็ม (`title`); ตารางในหน้า Overview (`.asset-row`) ตัดด้วยวิธีอื่น ดูข้อ 6.20; dropdown เลือกสาขาในหน้านี้เรียง A–Z (`populateBranchFilter()` ใช้ `localeCompare('en', numeric)`, "ทุกสาขา" อยู่บนสุดเสมอ)
20. **ตารางรายการ Asset ในหน้า Overview (`.asset-row` / `.asset-head`, 2026-11-09 บ่าย):** รายละเอียด/ชื่อ asset, Serial, Location และ Employee แสดงบรรทัดเดียว ตัดด้วย `...` (class `.asset-cell-1l` + `title` แสดงข้อความเต็มเมื่อชี้เมาส์; ใน `@media print` ปิดการตัดเพื่อให้รายงานมีข้อมูลครบ); คอลัมน์ใช้ `minmax(0,Nfr)` (ต้องมี `min-width:0` ไม่งั้นข้อความยาวดันตารางล้น) และ Qty/Status กว้างขึ้นให้ชิดขวา; หัวคอลัมน์ "Department" เปลี่ยนเป็น **"Dept."** (ใน `OVERVIEW_SORT_COLUMNS` — ส่วนหัวคอลัมน์ในไฟล์ export Excel `OVERVIEW_EXPORT_HEADERS_OFFICE` ยังเป็น "Department"); `.content-body` ขยาย `max-width` จาก 1480px เป็น 2400px เพราะ sidebar ซ่อนอัตโนมัติแล้วเนื้อหาควรเต็มจอ
21. **ชิปอุปกรณ์ที่พนักงานถือครอง (2026-11-14, หน้า "พนักงาน"):** แหล่งข้อมูลคือตาราง `employee_holdings` (`migration_employee_holdings.sql` — **ต้องรันใน Neon ก่อน deploy `main.py` และก่อนใช้ปุ่ม Import ถือครอง**) ที่ import จากไฟล์ User Asset List (CSV/TSV ของ HQ: 1 คน = Notebook/PC + Monitor + กระเป๋า) ผ่านปุ่ม "Import ถือครอง" → `POST /hq/employee-holdings/import` (hq_admin; แทนที่ข้อมูลเดิมทั้งชุดด้วย soft-delete `is_active=false`) และ `GET /hq/employee-holdings`; parser อยู่ฝั่ง `dashboard.html` (`parseHoldingsFile()` — แถวหัวแผนกหาจากคอลัมน์ `Computer Name`, PC→`CPU`, อย่างอื่นที่อยู่ช่อง Computer→`Notebook`, กระเป๋าโน้ตบุ๊กไม่นำเข้าเพราะไม่มีเลข Asset); ชิปโชว์เฉพาะที่ไฟล์ระบุว่าถือ **เขียว** = หา Asset ใน Asset Summary เจอ (จับคู่ด้วย Serial ก่อน, ไฟล์ไม่มี Serial ค่อยลองเลข Asset โดยแก้ `COMO`→`COM0`), **แดง** = ตรวจสอบไม่ได้ (ชี้เมาส์ดูเหตุผล); ชื่อในไฟล์จับคู่กับ `employees.full_name` แบบโทเคนทุกตัวต้องอยู่ในชื่อเต็มและเจอคนเดียวเท่านั้น (ชื่อที่จับคู่ไม่ได้ลิสต์ไว้ใต้ตาราง); ข้อมูลในไฟล์เองมี Serial ซ้ำข้ามคน และเลข Asset ที่ไม่มีส่วน SEQ/พิมพ์ผิด จึงเป็นเรื่องปกติที่หลายชิปเป็นแดง — แก้ที่ไฟล์ต้นทางหรือ Asset Summary แล้ว import ใหม่
22. **กฎอุปกรณ์อายุ 5 ปี + สรุปรายแผนก (2026-11-14, หน้า "พนักงาน"):** ชิปอุปกรณ์มีตัวบอกอายุ — **ม่วง `5+`** = ซื้อมาครบ 5 ปีแล้ว (ควรเปลี่ยน), **ส้ม `5`** = จะครบ 5 ปีภายในปีปฏิทินนี้ (วางแผนเปลี่ยน) (`EMP_AGE_YEARS`, `deviceAgeInfo()` ใน `dashboard.html`); วันที่ซื้อใช้ `assets.purchase_date` ของ Asset ที่จับคู่เจอ (ต้องไหลผ่าน `purchaseDate` ใน item ของ `buildStoresFromRealAssets()`) ถ้าไม่เจอใช้ปี-เดือนที่ฝังในเลข Asset (`COM012022090002` = 2022-09, `purchaseDateFromAssetCode()`) ถ้าไม่มีทั้งคู่ = ไม่ทราบอายุ (ไม่แสดงตัวบอก); มีตัวกรอง "อายุอุปกรณ์" (`#empAgeFilter`) และการ์ดสรุปรายแผนก (`#empDeptGrid`: จำนวนพนักงาน active + กี่คนถือเครื่องเกิน/ครบ 5 ปี, ชี้เมาส์ดูชื่อ, คลิกเพื่อกรองแผนก)
23. **แผนงานอนาคต (ยังไม่ได้ทำ — ผู้ใช้แจ้งทิศทางไว้ 2026-11-14):** ต่อยอดจากข้อมูลถือครองไปเป็นการ **ส่งมอบ Asset ให้พนักงานใหม่ / รับคืนจากพนักงานที่ลาออก** พร้อมเปิด-ปิด AD, Email, เบอร์โทร โดยอ้างอิงวันที่ HR แจ้งเข้า-ออกเป็นหลัก และต้องมี **รายงานที่มีลายเซ็นหัวหน้า (Approve)**; สิ่งที่ต้องเตรียมก่อนทำ: ตาราง `employees` ยังไม่มีวันเริ่มงาน/วันลาออก, `employee_holdings` ผูกด้วยชื่อ (ควรผูกด้วย `employee_id` และมี asset จริง ไม่ใช่แค่ serial), ต้องมีตารางคำขอ/การอนุมัติ (ผู้ขอ, หัวหน้าที่อนุมัติ, วันที่, สถานะ) และรูปแบบรายงานพิมพ์ที่มีช่องลายเซ็น (มีแม่แบบ `.sig-block` ในหน้า Overview ให้ดูได้)
24. **สมุดบันทึกการถือครอง (ledger) + ปุ่ม Import เดียว (2026-11-14, หน้า "พนักงาน"):** `employee_holdings` เปลี่ยนเป็น ledger — 1 แถว = 1 ช่วงที่คนหนึ่งถืออุปกรณ์หนึ่งชิ้น (`ended_at` NULL = ถืออยู่); **ต้องรัน `migration_holdings_ledger.sql` ใน Neon ก่อน deploy `main.py`** (ตรวจ cols = 17) ไม่งั้น `/hq/employee-holdings*` 500; ปุ่ม `⬆ Import` ปุ่มเดียวเปิดหน้าต่างเลือกชนิดไฟล์ (พนักงาน HR / ถือครอง); Import ถือครอง = merge ไม่ลบเดิม (คนเดิมไม่เปลี่ยน, คนใหม่ = โอนอัตโนมัติ); คีย์อุปกรณ์ `asset_key` = Serial ก่อน ไม่งั้นเลข Asset ที่มี `SEQ` (เลขที่ไม่มี SEQ ใช้ร่วมหลายเครื่อง จึงไม่ใช้เป็นคีย์); วันเริ่มถือของแถวจากไฟล์ = ปี-เดือนในรหัส Asset (`purchaseDateFromAssetCode`) ถ้าไม่มีใช้ `purchase_date` ของ Asset Summary; คลิกชื่อพนักงาน → drawer (`#empDrawer`: กำลังถือ/ประวัติ/รับต่อจาก/ส่งต่อให้/รับคืน/มอบ Asset ให้คนนี้); drawer ของ Asset มีกลุ่ม "ผู้ถือครอง" (`#holderGroup`, `renderAssetHolders()`); endpoints เพิ่ม: `POST /hq/employee-holdings/assign`, `POST /hq/employee-holdings/{id}/return`
25. **Template นำเข้าอุปกรณ์ที่ถือครอง (2026-11-14):** ไฟล์ `template_employee_holdings.xlsx` (ชีต `Holdings` + `วิธีกรอก`; ดาวน์โหลดจากปุ่มเล็ก "⬇ Template" มุมซ้ายล่างของหน้าต่าง Import) — 1 แถว = อุปกรณ์ 1 ชิ้น คอลัมน์: `Employee ID, Full Name, Department Code, Device Type (Notebook/CPU/Monitor/UPS), Model, Asset Code, Serial No, Start Date (YYYY-MM-DD|YYYY-MM), Note`; ต้องมี Employee ID หรือ Full Name + Device Type + (Serial หรือ Asset Code); ถ้ามี Employee ID จับคู่คนด้วยรหัสก่อน ไม่ต้องเดาจากชื่อ; Start Date ว่าง = ใช้ปี-เดือนจากเลข Asset; แถวที่ไม่ครบแจ้งพร้อมเลขแถว (ข้ามเฉพาะแถวนั้น); ตรวจรูปแบบที่ `parseHoldingsTemplate()` (แถวหัวต้องมี `Device Type`) — ไม่เจอหัวนี้จะ fallback ไปอ่านไฟล์ User Asset List แบบเดิม; รับ .xlsx/.xls (อ่านด้วย SheetJS ชีต `Holdings`) และ CSV/TSV; ห้ามเปลี่ยนชื่อหัวคอลัมน์ ถ้าแก้รายการแผนกต้องแก้ validation ในไฟล์ template ให้ตรงกับ `OFFICE_DEPARTMENTS`; **เติมเลข Asset อัตโนมัติ:** แถวที่มี Serial แต่ไม่มีเลข Asset (หรือเลขไม่มี SEQ) → `onHoldingsFileChosen` ดึง `barcode` เต็มจาก Asset Summary ด้วย Serial (`buildAssetVerifyIndex().bySerial`) ใส่ `asset_code` ก่อนส่ง import (พรีวิวบอกจำนวนที่เติมได้/ที่หาไม่เจอ); drawer พนักงานโชว์เลข Asset จาก Asset Summary ให้รายการเก่าที่ยังไม่มีเลข; ตอน "มอบ Asset" ส่ง `asset_code = barcode` เต็มเสมอ; ต้องโหลด Asset Summary ให้เสร็จก่อน Import ไม่งั้นจะหาไม่เจอ
26. **แก้ไขการถือครองรายบุคคล (2026-11-14, drawer พนักงาน):** Import = ข้อมูลจำนวนมากจากไฟล์, drawer พนักงาน = แก้รายคน; แต่ละรายการมีปุ่ม **แก้ไข** (`PATCH /hq/employee-holdings/{id}` — แก้ชนิด/รุ่น/Serial/เลข Asset/วันเริ่มถือ เพื่อแก้ที่คีย์ผิดหรือเติมเลขที่เพิ่งหาเจอ ไม่เก็บค่าเก่าเป็นประวัติ; ถ้า Serial/เลขใหม่ไปชนกับคนอื่นที่ถืออยู่ → 409 ให้ใช้ "มอบ Asset" แทน; แก้ได้ทั้งรายการที่ถืออยู่และในประวัติ), **เปลี่ยนเครื่อง** (`returnHolding` ด้วยวันที่เลือก + `assign` เครื่องใหม่ → เครื่องเก่าเข้าประวัติ "รับคืน") และ **รับคืน**; เพิ่มเครื่องที่ยังไม่มีใน Asset Summary ได้ด้วยปุ่ม "เพิ่มด้วย Serial เอง" (`openManualAdd()` → `assign` พร้อม Serial อย่างเดียว; ถ้า Serial เจอใน Asset Summary จะเติมเลข Asset ให้เอง); Asset Tag ขึ้นเองภายหลังเมื่อ Serial ปรากฏใน Asset Summary (จับคู่ตอนแสดงผลด้วย `buildAssetVerifyIndex().bySerial` — ไม่ได้เขียนทับ DB จนกว่าจะกดแก้ไข/บันทึก); ระบบไม่สร้างเลข SEQ เอง ต้องมาจาก Asset Summary/ต้นทางเท่านั้น; ใช้ได้เฉพาะ `hq_admin`; main.py เพิ่ม endpoint `PATCH` นี้ (ไม่ต้องรัน migration)
27. **วิธีวินิจฉัยชิปแดงในหน้า "พนักงาน" (2026-11-17)** — ชี้เมาส์ที่ชิปหรือเปิด drawer พนักงานเพื่อดูเหตุผล (`verifyHolding()`); สาเหตุที่เจอจริง:
   - **ชื่อในไฟล์ถือครองไม่ตรง `employees.full_name`** → รายการไม่ขึ้นที่พนักงานคนนั้นเลย (เช่น ไฟล์ `Vimol S` ≠ ระบบ `Vimols Chaiyarungrote`, กฎจับคู่คือทุกโทเคนของชื่อในไฟล์ต้องอยู่ในชื่อเต็ม) — แก้ถาวรด้วยการกรอก **Employee ID** ใน Template ตอน Import; แก้เฉพาะหน้าด้วย `UPDATE employee_holdings SET employee_id='H…' WHERE person_name='…' AND ended_at IS NULL` (`empIdOfHolding()` ใช้ `employee_id` ก่อนชื่อ)
   - **แถวถือครองมี Serial แต่ master ไม่มี Serial นั้น** → ชิปแดง "ไม่พบ Serial … ใน Asset Summary"; **เมื่อมี Serial อยู่ ระบบจะไม่ลองจับด้วยเลข Asset ต่อ** (ลองเลข Asset เฉพาะแถวที่ไม่มี Serial); ช่อง "Serial no." ใน Asset Summary จะแสดงเลข Asset เต็มแทนเมื่อ Serial ว่าง (ไม่ใช่ Serial จริง) — ทางแก้: สแกนที่ Office Scan (Dashboard ใช้ `serial_found` จากการสแกนก่อน `assets.serial_no` ใน `buildStoresFromRealAssets()`) หรือ `UPDATE assets SET serial_no=… WHERE asset_code=… AND seq=…`
   - **เครื่องไม่มีใน master เลย** → เพิ่มด้วย Import หรือ `INSERT` (รูปแบบแถว: `qr_key` = `asset_code`+`SEQ`+seq เช่น `COM012022070003SEQ000`, `location_name`, `purchase_date`, `qty`=1, `status`='active', `is_active`=true) — `location_name` ใส่ให้ตรงกับแถวอื่นของที่ตั้งเดียวกัน (เช่น `Office` สำหรับ `0099999`); ไม่ใส่ `import_batch_id` (แถวนี้จะไม่ถูกกระทบถ้า Undo batch อื่น)
   - **Asset Summary ยังโหลดไม่เสร็จ** ตอนเปิดหน้า → ชิปแดงชั่วคราว (เปิด Asset Summary ให้โหลดก่อน/รีเฟรช)
   - **ยังไม่ได้ทำ (เสนอไว้):** ชิป **สีเหลือง** "พบเลข Asset แต่ master ยังไม่มี Serial/SEQ" โดยจับด้วยเลข Asset เมื่อรหัสนั้นใน master ยังไม่มี Serial เลย — รอผู้ใช้สั่ง
28. **ไฟล์ Import Asset Master (`/hq/assets/import/*`, ตรวจโค้ดจริง 2026-11-17):** `_parse_asset_excel()` อ่านตาม **ลำดับคอลัมน์** ไม่ใช่ชื่อหัว (ข้ามแถวที่ 1): A=Asset Code, B=SEQ (text เช่น `000`), C=Location Code, D=Location Name, E=Name, F=Status (`A`=active/`D`=disposed/`T`=transferred/`M`=missing; ค่าอื่น → active + เตือน), G=Serial, H=วันที่ซื้อ (วันที่ Excel / `DD/MM/YYYY` ค.ศ.-พ.ศ.), I=Qty, J=Price, K=ค่าเสื่อมสะสม, L=NBV, M=แผนก (ไม่บังคับ, ต้องเป็นรหัสใหม่ 12 ค่า); แถว `Grand Total`/`รหัสสินทรัพย์` ถูกข้าม; .xls/.xlsx ≤ 10 MB; คีย์ซ้ำ `(asset_code, seq)` — **แถวที่ยัง active ถูกข้าม (ไม่ทับ)**, แถวที่เคย Undo (`is_active=false`) ถูก reactivate+อัปเดต → Import ซ้ำเติมเฉพาะของที่ขาดได้โดยไม่กระทบข้อมูลสแกน/Write off/ย้าย Location; `/hq/assets` แสดงเฉพาะ `status='active'` (ของ T/D/M จึงไม่ปรากฏใน Asset Summary); **master ก้อนใหญ่ (~39.7k แถว, ปี 1998–2026, `imported_at` 2026-06-10) ไม่มี batch ใน `import_batches`** (มีเฉพาะไฟล์เล็กๆ ตั้งแต่ 30 มิ.ย. 2026) จึงย้อนดูต้นทาง/Undo ไม่ได้ — ครั้งต่อไปจดชื่อไฟล์+เงื่อนไข export ไว้
   - **รายงาน ERP `Asset Com01(A) Y2020 - 2026.xls` (31 คอลัมน์) Import ตรงๆ ไม่ได้:** รหัส Asset เขียนเฉพาะแถวแรกของกลุ่ม (แถวถัดไปเว้นว่าง) มีแถว `… Total`/`Grand Total` คั่น และตำแหน่งคอลัมน์ต่างจาก A–M (index 0-based: SEQ=5, location=11, แผนก=14, ชื่อที่ตั้ง=16, สถานะ=18, Serial=20, วันที่ซื้อ=22, ชื่อ=24, qty=26, ราคา=27, ค่าเสื่อมสะสม=29, NBV=30) ต้องแปลงก่อน; รายงานนี้เป็น **สถานะ A เท่านั้น** (1,457 แถว, ปี 2020–2026); **ชื่อสินทรัพย์มีแค่ 374 แถว** (ปี 2022 มี 4/111) แถวใหม่ที่เข้าไปจะไม่มีชื่อ; **Qty เป็น 2.0 ทุกแถว** ขัดกับหน้า ERP (1.00) — อย่าเชื่อ ตั้งเป็น 1; Serial 2 แถวมีคำนำหน้า `S/N.` ต้องตัดออก; Serial ซ้ำหลายแถวในไฟล์ 7 ค่า (เช่น `R9KYJ10418`) เป็นปัญหาข้อมูลต้นทาง
29. **ผลเทียบ master กับ ERP (2026-11-17):** COM01 ปี 2022 ใน master = ในรายงาน ERP **111 แถวตรงกันเป๊ะ** (รหัส/SEQ/ที่ตั้ง/วันที่ซื้อ) → master ที่ Import ไว้ตรงกับรายงานสถานะ A; **เลขรันนิ่งที่ขาด** (เทียบเลขต่อเนื่องรายเดือนของปี 2021–2026 ≈ 516 เลข: COM01 6 = `COM012022070001`–`0004` และ `COM012026040002`,`0003`; FUR 5; SFU01 372; SFU02 131; SFU03/04 อย่างละ 1) **ยังไม่ยืนยันสาเหตุ** — น่าจะเป็นสถานะ T/D/M ใน ERP (หน้า ERP ของ `COM012022070003` แสดงสถานะ `T…` และไม่อยู่ในรายงาน A) ไม่ใช่ตกหล่นตอน Import; ปีเก่า 2010–2016 ขาดมากน่าจะเป็นของตัดจำหน่ายแล้ว; ปีที่มีรายการน้อย (2020=797, 2025=547) มีครบ 12 เดือน เป็นรูปแบบซื้อเป็นก้อนจริง ไม่ใช่ข้อมูลหาย; **รายการซื้อหลัง 26 มิ.ย. 2026 ยังไม่เข้า master** (รายงาน ERP มี 60 แถว COM01: 202608=5, 202609=4, 202610=26, 202611=25); **Monitor LG MP400 `COM012022070003` ของคุณ Apisara ยังไม่มีใน master** (INSERT ที่ให้ไว้ยังไม่ยืนยันว่ารัน) — รอฝ่ายบัญชีชี้แจงสถานะ T ก่อนตัดสินใจเพิ่ม
30. **Serial ใน master (COM01) และล็อต Dell Pro14 ธ.ค. 2025 (2026-11-17):** COM01 ที่ master ไม่มี Serial มี 236 แถว → เติมแล้ว 22 (ERP มี Serial 6: `COM012022120002` ลำดับ 001-002, `COM012025120001` 001-003, `COM012025120007` 003; ล็อต Dell Pro14 `COM012025120001`–`0007` ครบ **20 เครื่อง 20 Serial** ตรวจแล้วไม่ว่าง/ไม่ซ้ำ) → **เหลือ 214 แถว** (ปี 2016–2019 = 119 ยังไม่ได้เทียบ ERP เพราะไฟล์ที่มีครอบคลุมแค่ 2020+; ปี 2020–2025 = 95 ที่ ERP ก็ไม่มี Serial; จัดเป็น "ควรมี Serial" 141, "อาจมี" 16, "ไม่จำเป็น" (สายต่อ/License) 57) — ต้องได้ Serial จากตัวเครื่อง/เอกสารจัดซื้อ/ฝ่ายบัญชี; **SEQ ภายในรหัสของล็อต Dell Pro14 เรียงตาม Serial (ค่าเริ่มต้น) ยังไม่ได้ยืนยันกับสติกเกอร์ที่ตัวเครื่อง** — ถ้าไม่ตรง ตอนสแกนจริงจะขึ้นเตือน "Serial ไม่ตรง"; การจัดรหัสของล็อตนี้ใช้เหตุผลว่าซื้อเป็นก้อนตามกลุ่มแผนก (Finance `…01`, IT `…02`+`…07`, Merch/Distribution `…03` (มีสำรอง 1), Retail/RE/DM `…04`, Warehouse `…05` อยู่ที่ `0068000`, Marketing `…06`); **การโอนเครื่องตอน Import:** Serial เดิมแต่ผู้ถือใหม่ (เช่น Sasirin→Ingti-on `8KBQGC4`, Songpol→Kittipong `64CQGC4` ที่ลาออก) ระบบปิดรายการคนเก่า (`ended_reason='transfer'`) แล้วเปิดรายการใหม่ **โดยใช้วันที่ Import เป็นวันสิ้นสุด/วันเริ่ม** (2026-11-17) ไม่ใช่วันลาออกจริง — วันเริ่มถือของคนใหม่แก้ได้ที่ปุ่ม "แก้ไข" แต่ **วันสิ้นสุดของคนเก่ายังแก้ผ่านหน้าจอไม่ได้** (ต้อง SQL; เสนอเพิ่มช่องวันที่รับคืน/สิ้นสุดไว้แล้ว ยังไม่ได้ทำ); ข้อมูลถือครองที่ควรแก้ผ่านปุ่ม "แก้ไข": รหัสของ Wanmongkol พิมพ์เป็น `COM01202`**`6`**`120002` (ควรเป็น `2025`) และ Dipankar ไม่มีรหัส (ควรเป็น `COM012025120007`) — ชิปเขียวได้อยู่แล้วเพราะจับคู่ด้วย Serial
31. **UI Redesign แดง (2026-11-20, `dashboard.html` หน้าตาเท่านั้น ไม่แตะ backend/DB):** ธีมแดง (`--red-500:#D5001C`), ฟอนต์ Inter + Sarabun + IBM Plex Mono; **sidebar แดงกว้าง 232px (`--sb-w`) แสดงชื่อเมนูเต็ม** — จอ ≥1280px แสดงตลอด (`.app{padding-left:var(--sb-w)}`), จอ <1280px เป็น drawer เปิดด้วยปุ่ม `#sbToggle` → `toggleSidebar()` (class `sb-open` บน `#appRoot`, `#sbBackdrop`, กด Esc ปิด); **ยกเลิกการซ่อนอัตโนมัติของข้อ 6.15 และไอคอนล้วนของข้อ 6.18** (`.sb-edge` ถูกซ่อนด้วย CSS แต่ยังอยู่ใน DOM); โลโก้ใช้ `bata_logo.png`; header มี `#pageTitle` + `#pageSubtitle` (ตั้งจาก map `SUB` ใน wrapper ของ `showPage`) + ชิปองค์กร; หน้า Dashboard มีแบนเนอร์ `#heroBanner` (`assets/fix_asset_banner.webp` ตัดขอบขาวแล้ว 2148×348 ใช้ CSS `aspect-ratio:6/1; max-height:230px; object-fit:contain; border-radius:12px`; ซ่อนตอนพิมพ์; **ห้ามวาดแบนเนอร์ใหม่ด้วย CSS/AI และห้ามบีบภาพให้ผิดสัดส่วน**), KPI 6 ใบ, และแถว 3 แผง (ความคืบหน้ารายสาขา / สาขาที่ยังเหลือมากที่สุด / สิ่งที่ต้องดูแล); id/handler เดิมครบ เพิ่มใหม่: `appSidebar`, `heroBanner`, `pageSubtitle`, `sbBackdrop`, `sbToggle`; ตัวเลขทุกตัวคำนวณจากข้อมูลจริง (ตัวเลขใน design package เป็นตัวอย่างเท่านั้น)
32. **แยกเมนู Store / Office / Employee (2026-11-20 เย็น, `dashboard.html` หน้าตา+การกรองฝั่ง client ไม่แตะ backend/DB) — แทนที่เมนู "Store (รายสาขา)" และ "สถานะสาขา" ในรายการ changelog 2026-11-20 รอบแรก:** เมนูในกลุ่ม "สาขา" เรียง Dashboard → **Store** (`#navStore`) → **Office** (`#navOffice`) → Asset Summary → ไม่พบใน Master; เมนู `สถานะสาขา` (`#navBranchGrid`) ถูกรวมเข้า Store แล้ว (`showPage('branchGrid')` ยังใช้ได้เป็น alias ของ `store`); เมนูพนักงานเปลี่ยนชื่อเป็น **Employee** (หัวกลุ่มยังเป็น "พนักงาน", ข้อมูลข้างในเหมือนเดิม)
   - **รหัส Office = ขึ้นต้น `009` ทุกตัว + `0068000`** (`isOfficeStoreCode()`, ยืนยันกับ DB 2026-11-20: `0068000` Warehouse 3,419, `0099993` IT Hold 109, `0099994` IT 271, `0099995` IT Tem 284, `0099999` Office 1,151 รวม 5 รหัส 5,234 asset; ที่เหลือคือสาขา — prefix 005=185 รหัส, 006=2, 007=9) — ถ้ามีรหัส Office เพิ่มต้องแก้ฟังก์ชันนี้
   - **Store:** `showPage('store')` แสดงกระดานสถานะ 3 กลุ่ม (`renderBranchGrid()` นับเฉพาะ `branchStores()`) → กดการ์ดแล้ว `openStore(name)` → `showPage('storeDetail')` เข้ารายละเอียดเดิม (`#pageOverview.mode-store`) มีปุ่ม `#storeBackBtn` กลับหน้า Store และช่องค้นหาเฉพาะสาขา
   - **Office:** `showPage('office')` เข้ารายละเอียดทันที (ใช้ `#pageOverview.mode-store` ร่วมกับ Store; `viewScope='office'`) เปิดที่ `0099999` ก่อน (`defaultOfficeCode()` ดู `OFFICE_VIEW_CODES`) — **ซ่อนหัวข้อ `#branchWorkspace` และช่องค้นหา `.store-switcher` ตามที่ผู้ใช้สั่ง จึงยังไม่มีทางสลับไปดู `0068000`/`0099993–5` ในหน้า Office (เสนอไว้: ชิปเลือก 5 รหัส — รอผู้ใช้สั่ง)**; ชิปกรองแผนกขึ้นเฉพาะ `OFFICE_VIEW_CODES = ['0099999','0099993']` (`0099994`/`0099995`/`0068000` ไม่มีชิปแผนก — เสนอเพิ่มไว้ ยังไม่ได้ทำ)
   - `scopeStores()` / `applyScopeUI()` กรอง datalist + `handleStoreSwitch()` ตาม `viewScope`; ชื่อหน้า: Store / `Store (รายละเอียดสาขา)` / Office / Employee; การ์ด Dashboard (สาขาตรวจครบ/ที่ยังไม่เริ่ม) และการคลิกสาขาในการ์ด "สาขาที่ยังเหลือมากที่สุด" ผ่าน `openStore()` (รหัส Office ไปหน้า Office เอง) — Dashboard ยังนับรวมทั้ง Store+Office
   - **หน้า Employee (2026-11-20 เย็น 2, ปรับข้อ 6.22):** ลบการ์ด "แผนกไม่ตรง"/"รหัสแผนกของ Office" ออกจากหน้านี้ (`atDeptMismatch`/`snDepts` ไม่มีใน DOM แล้ว, `_hmSet` ข้ามอัตโนมัติ); ใส่การ์ดอายุอุปกรณ์ 2 ใบ `#empAgeCards` (`renderEmpAgeCards()`: 5+ ครบแล้ว / 5 ครบปีนี้ — แสดงชื่อพนักงานแต่ละกลุ่ม คลิกชื่อเปิด drawer, คลิกหัวการ์ด = กรองตารางผ่าน `#empAgeFilter` (`setEmpAgeCard()`), ปุ่ม "เรียง" สลับชื่อ A–Z/แผนก (`toggleEmpAgeSort()`)); การ์ดแผนก `#empDeptGrid` เหลือ ไอคอน + รหัส + จำนวนคน (active) เท่านั้น — ไอคอนมาจาก `DEPT_ICONS` ตามรหัส (รหัสใหม่ที่ไม่รู้จักจะเป็นวงกลมเส้นประ ต้องเพิ่มใน map นี้)
33. **ชนิดอุปกรณ์ที่ถือครองเพิ่ม UPS (2026-11-20 ค่ำ, `9f2e381`):** เดิมมีแค่ Notebook / CPU / Monitor ทำให้เครื่องสำรองไฟ (เช่น `UPS (Eco II)` ของ Warunyupha Laoo) ถูกมอบเป็น "Notebook" — ตอนนี้เป็น **Notebook / CPU / Monitor / UPS** ทั้ง 3 จุดต้องตรงกัน: `HOLDING_DEVICE_TYPES` ใน `main.py` (มอบ/แก้/import ตอบ 400 ถ้าไม่อยู่ในลิสต์), `HOLDING_TYPES` + `HOLDING_TYPE_LABEL` ใน `dashboard.html` (ใช้ใน `_typeSelect()` ของฟอร์มแก้ไข/เพิ่มด้วย Serial เอง และ dropdown ฟอร์ม "มอบ Asset"; UPS แสดงเป็น "UPS (เครื่องสำรองไฟ)"), และ Data Validation คอลัมน์ Device Type ใน `template_employee_holdings.xlsx` (`parseHoldingsTemplate()` รับ `ups`); `guessDeviceType()` เดา UPS จากชื่อที่มี `UPS`/`สำรองไฟ`; ตาราง `employee_holdings.device_type` เป็น TEXT ไม่มี CHECK จึงไม่ต้องรัน migration; **รายการ UPS ที่เคยบันทึกเป็น Notebook ไม่เปลี่ยนเอง ต้องกด "แก้ไข" แล้วเปลี่ยนชนิด**; ถ้าจะเพิ่มชนิดใหม่อีกต้องแก้ทั้ง 3 จุดนี้ (และ parser ไฟล์ User Asset List แบบเดิมยังเดาได้แค่ CPU/Notebook/Monitor); ข้อความ error ของ backend/แถวใน Template ระบุ "Notebook / CPU / Monitor / UPS"
34. **Compact layout สำหรับซูม 100% (2026-11-21, `dashboard.html` CSS เท่านั้น):** บล็อก `@media (min-width:1280px)` ท้าย `<style>` หลัก (ต่อจาก `@media print{.hero-banner…}`) ตั้ง token `--sb-w:200px; --hdr-h:56px; --pad-x:20px; --gap:12px; --fs-base:14px` + ลด padding/ฟอนต์ของ header, KPI (สูง ~112px), `.home-section`, ตาราง (`.as-table`, `.asset-row`) — ใช้ขนาดจริง ไม่ใช้ `zoom`/`transform:scale`; <1280px ยังเป็น drawer ค่าเดิม (header 72px, ฟอนต์ 15px); **แบนเนอร์** แก้เป็น `aspect-ratio:2148 / 348; object-fit:contain; height:auto; width:100%` (ตรงสัดส่วนไฟล์จริง ไม่ยืด) จึงสูง ~182px ที่ 1366 และ ~272px ที่ 1920 — ถ้าจะให้เตี้ยลงต้องเปลี่ยนไฟล์ภาพ ห้ามบีบ/ตัดด้วย CSS; ข้อ 6.31 เรื่อง `--sb-w:232px` ใช้เฉพาะ <1280px แล้ว

35. **Store Scan (`index.html`) ออกแบบใหม่ + ตัวเลขความคืบหน้าแหล่งเดียว (2026-11-21, หน้าตา + logic ฝั่ง client ของแอพสแกนสาขา ไม่แตะ `main.py`/schema/DB/Dashboard/`office.html`):**
   - **สาเหตุบั๊กเดิม:** หน้าสแกนรวม `CHECKLIST.length + noQRList.length` เป็นยอดรวม (200) ส่วน Summary ใช้ `S.total` ที่ตั้งเฉพาะใน `loadChecklist` และถูกรีเซ็ตเป็น 0 เมื่อโหลดล้มเหลว → ขึ้น Total 0 / Pending 0 / "ALL ASSETS SCANNED" ทั้งที่ยังไม่ตรวจครบ
   - **โมเดลกลาง:** `getProgress()` คืน known/validated/stale/total/done/pending/flagged/matched/pct/unmatched/noqr/scannedAll/complete — นับเฉพาะรายการใน `CHECKLIST` (Master) ที่อยู่ใน `S.scanned` และ log ล่าสุดไม่ใช่ unmatched; รายงานไม่มี QR (`noQRList`) และรายการนอก Master **ไม่ปนในตัวหาร/ตัวตั้ง** (แสดงแยก, ยังไม่ผูกกับ Master — ต้องแก้ backend ถ้าจะผูก); หน้าสแกนและ Summary ใช้ฟังก์ชันนี้ร่วมกัน
   - **สถานะ Master:** `MASTER = {ok, loadedAt, error, auth, loading}` + `SYNC = {ok, at}`; `renderMasterState()` แสดงแถบ `.mw` (auth/loading/unknown/stale/sync) และปิดปุ่ม `.js-close-btn`; `retryMaster()`; `loadChecklist` เก็บ CHECKLIST เดิมไว้เมื่อโหลดใหม่ล้มเหลว (ล้างเฉพาะเมื่อเปลี่ยนสาขาผ่าน `CHECKLIST_BRANCH`), ตีความ 401/403 และ Master ว่างเป็น "ไม่ทราบ" **ไม่ใช่ 0 หรือครบ** และไม่ขึ้น ALL ASSETS SCANNED เมื่อสถานะไม่ทราบ; `openCloseModal` เป็น async ตรวจ Master+sync ใหม่ก่อนเปิด (เพิ่ม 2 API calls) — Master ว่าง/ไม่ทราบ = ปิดงานไม่ได้; `doLogout` รีเซ็ตทั้งหมด
   - **ไม่แตะ:** HID (`initUrovoScanner`, `S.cd`, timer 300ms, Enter), `scan()`/`commit()`/`rMatch`/`rSerial`, API, auth
   - **หน้าตา:** ธีมแดง `#D5001C` + navy `#0B1F44`, ฟอนต์ Inter/Sarabun, วงแหวนความคืบหน้า, แท็บ Checklist (รอตรวจ/ตรวจพบ/ไม่พบ/ไม่มี QR), Scan Log มีช่องค้นหา + ชิปกรอง (`setLogFilter`/`setLogQuery`/`renderLogList`), Summary จัดลำดับ KPI (`.sm-hero` + `.kc`); ปุ่มกดได้ ≥44px; ทดสอบ 360/390/430px (Playwright 25 เคส ผ่านหมด) — **ยังไม่ได้ทดสอบกับ API จริง/เครื่อง Urovo จริง/อัปโหลดรูป/ขั้นตอนปิดงานเต็ม**
   - **ข้อจำกัดที่ทราบ:** จำนวน "นอก Master" มาจาก log ในเครื่อง (หายถ้าล้าง localStorage เพราะ `/sessions/{id}/scans` คืนเฉพาะรายการใน Master)

36. **Header กลางของ Store Scan (2026-11-21):** `<header class="hdr" id="gHdr">` อยู่ตัวเดียวเหนือ `#sl` (ไม่อยู่ใน `#ss` แล้ว) ใช้ร่วม 3 หน้า (Store Scan / Scan Log / Session Summary) — โลโก้ `assets/bata_logo_white.png` + เส้นแบ่งขาว + "Fix Asset"/"Asset Audit System" + ปุ่มเสียง `#voice-toggle-btn` (`toggleVoice()`) + Sign out (`doLogout()`) + `#hinfo` (ซ่อนด้วย CSS แต่ต้องอยู่ใน DOM เพราะ JS เขียนค่า); สูง 54px sticky `top:0 z-index:50`; **แสดงเฉพาะหลัง Login** ผ่าน `body.in-app` ที่ `go(id)` สลับ (`id !== 'sl'`) — ถ้าจะเพิ่มหน้าใหม่ที่ไม่ควรมี Header ต้องแก้เงื่อนไขนี้; Scan Log/Summary มีแถบชื่อหน้าแยก `.pg-bar` (สูง 52px sticky `top:54px z-index:45`, ปุ่ม `.pg-back` → `go('ss')`) **ชื่อหน้าห้ามอยู่ใน Header**; หน้า Store Scan ใช้การ์ด "Store Scan" เป็นชื่อหน้า; offset ที่ต้องตรงกัน: `.mw{top:54px}` (หน้าสแกน), `.pg-bar ~ .mw{top:106px}`, `.lf-bar{top:106px}` (= 54+52) — เปลี่ยนความสูง Header/แถบชื่อหน้าต้องแก้ทั้งสามจุด; `body.in-app .screen{min-height:calc(100vh - 54px)}`; CSS `.back-hdr/.back-title/.back-sub` เดิมไม่ได้ใช้แล้ว (ยังค้างในไฟล์); ไม่ได้ตั้ง `viewport-fit=cover` จึงไม่มี safe-area ด้านบน; `office.html` ยังใช้ Header เดิม (ไม่แชร์โค้ด ตามข้อ 6.8)

37. **Store Scan: Computer ผ่านตาม master (2026-12-02, `index.html` เท่านั้น ไม่แตะ `main.py`/schema/DB/`office.html`):** `showAssetResult()` — Computer ที่ master **มี** Serial ขึ้น VERIFIED (`rMatch`) + `commit/queueScanLog('matched',{})` ทันที ไม่บังคับกด "Serial matches" (ยึด master เป็นหลัก); Computer ที่ master **ไม่มี** Serial (เดิมผ่านอัตโนมัติ) ขึ้นการ์ดโทน amber `rSerialMissing()` ให้กรอก Serial จากเครื่อง (บังคับ) + รูป/remark (optional) แล้วกด SAVE SERIAL → `doSerialNew()` บันทึก `matched` + `serial_found` + `serial_match=null` (ไม่มี Serial ให้เทียบ); `rSerial()`/`doSerial()` (ปุ่ม Mismatch — Flag) ยังอยู่ในไฟล์แต่ไม่ถูกเรียกแล้ว; **`office.html` ยังเป็นพฤติกรรมเดิม** (ข้อ 6.8) ต้องแก้ซ้ำเองถ้าต้องการให้เหมือนกัน

38. **Store Scan: แป้นพิมพ์/จุดสถานะ/คำว่า COMPLETE (2026-12-02, `index.html` เท่านั้น ไม่แตะ backend/DB/`office.html`):** (1) ช่องสแกน `#mc` ถูก focus ตลอด (`initUrovoScanner` + interval 3 วินาที) ทำให้แป้นพิมพ์บนจอเด้งตลอด → เดิมตั้ง `inputmode="none"` เป็นค่าเริ่มต้น **แต่ทำให้เครื่อง Urovo หน้างานสแกนไม่ได้ (พิมพ์ได้) จึงเอาออกแล้วเมื่อ 2026-12-09 — ดูข้อ 6.48**; ปุ่ม `#kb-toggle` (`toggleKeyboard()`/`setKeyboard(hide)`) ปัจจุบันเป็นโหมด "ซ่อนแป้นพิมพ์" ที่ต้องกดเปิดเอง (ปิดไว้เป็นค่าเริ่มต้น, จำค่าใน `localStorage` คีย์ `hideKb`); (2) ลบแถบสถานะ "Hardware scanner ready / TAP TO FOCUS" ออก ใช้จุด `#sc-dot` หน้าหัวข้อ "สแกนหรือกรอกรหัสทรัพย์สิน" แทน (เขียว = ช่องสแกน focus อยู่, แดง `.off` = ไม่ได้ focus; `updateFocusStatus()` ควบคุม); (3) การ์ดผลสแกนที่พบใน master เปลี่ยนจาก VERIFIED เป็น **COMPLETE** (`rMatch`) และตัวเลือกสถานะ "✓ Complete (matched)" — ค่าที่เก็บยังเป็น `matched`; `dashboard.html`/`office.html` ยังใช้คำเดิม

39. **แบ่งหน้า Asset Summary (2026-12-02, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB):** เดิมปุ่ม "ก่อนหน้า/ถัดไป" ใต้ตารางเป็นแค่ `showToast(...)` (ไม่เคยแบ่งหน้าจริง) และตารางตัดที่ `filtered.slice(0,25)` ทำให้เห็นได้แค่ 25 แถวแรก — ตอนนี้ `renderAssetSummary()` แบ่งหน้าละ `AS_PAGE_SIZE = 25` ด้วยตัวแปร `asPage`/`asPageKey`, ปุ่มเรียก `asGoPage(±1)`, ป้ายตำแหน่ง `#asPageInfo`, ปุ่ม `#asPrevBtn`/`#asNextBtn` (disabled ที่หน้าแรก/สุดท้าย), แถบ `#asPagination` ซ่อนเมื่อผลลัพธ์ ≤ 25 แถว; เปลี่ยนตัวกรอง (คำค้น/สาขา/สถานะ/การ์ด KPI) → กลับหน้า 1 (เทียบ `asPageKey`), Refresh ด้วยตัวกรองเดิม → อยู่หน้าเดิม (clamp ไม่เกินหน้าสุดท้าย); เลข # ต่อเนื่องข้ามหน้า; `lastAssetSummaryExportList` ยังเป็นรายการที่กรองแล้ว**ทั้งหมด** (Export CSV/Excel ไม่ถูกตัดตามหน้า); **การพิมพ์ยังได้เฉพาะหน้าปัจจุบัน 25 แถว** (เหมือนเดิม — ถ้าต้องการพิมพ์ครบต้องขยายตอน `beforeprint` แบบหน้า Overview); ทดสอบด้วยข้อมูลจำลอง 60 แถว ผ่าน ยังไม่ได้ทดสอบกับข้อมูลจริง

40. **การ์ด KPI ของ Asset Summary ตามสาขาที่เลือก (2026-12-02, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB):** การ์ด Total/Verified/Pending/Missing (`#asTotal/#asVerified/#asPending/#asMissing`) ใน `renderAssetSummary()` นับจาก `kpiBase` = Asset ของสาขาที่เลือกใน `#asBranchFilter` (เทียบ `a.branch`) หรือทั้งหมดเมื่อเลือก "ทุกสาขา"; **ไม่ขึ้นกับคำค้น/ตัวกรองสถานะ/การ์ดที่คลิก** (เพื่อให้ภาพรวมของสาขายังครบ และการคลิกการ์ดเพื่อกรองยังทำงานเหมือนเดิม); เดิมการ์ดนับทั้งระบบเสมอ; ชื่อสาขาซ้ำกันจะถูกนับรวม (ตารางก็นับรวมเหมือนกัน); ทดสอบด้วยข้อมูลจำลอง ผ่าน ยังไม่ได้ทดสอบกับข้อมูลจริง

41. **ลบรายการถือครองที่มอบผิดคน (2026-12-02, `main.py` + `dashboard.html`, ไม่ต้องรัน migration):** drawer พนักงาน (`#empDrawer`) มีปุ่ม "ลบ" (`deleteHolding(id)`) ทั้งรายการ "กำลังถือครอง" และ "ประวัติ" → `DELETE /hq/employee-holdings/{id}?restore_previous=` (hq_admin เท่านั้น) **ลบแถวทิ้งถาวร ไม่เก็บประวัติและไม่มี audit log** ตามที่ผู้ใช้ต้องการ (ย้อนกลับไม่ได้ ต่างจากรับคืน/โอนที่เก็บประวัติ); ถ้ารายการที่ลบเป็นรายการถืออยู่ที่เกิดจากการโอน (`start_source='transfer'`) หน้าเว็บถามเพิ่มว่าจะคืนให้ผู้ถือก่อนหน้าไหม — ตกลง = `restore_previous=true` → backend เปิดรายการก่อนหน้าของ `asset_key` เดียวกันที่ปิดด้วย `ended_reason='transfer'` กลับเป็นถืออยู่ (`ended_at/ended_reason = NULL`); ทดสอบหน้าเว็บด้วยข้อมูลจำลองผ่าน **แต่ endpoint ยังไม่ได้ทดสอบกับ Postgres จริง**; deploy `main.py` ทำให้ทุกคน logout (session ใน memory)

42. **การ์ดอายุอุปกรณ์ 5+/5 ในหน้า Employee แบบใหม่ (2026-12-02, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB) — แทนที่รูปแบบ "แสดงรายชื่อ + ปุ่มเรียง" ในข้อ 6.32:** `#empAgeCards` แสดงเฉพาะจำนวนรวม (นับพนักงาน active ที่ `empAgeFlag` เป็น `over`/`soon`) ไม่มีรายชื่อและไม่มีปุ่มเรียงแล้ว (ลบ `toggleEmpAgeSort`/`empAgeSort`); คลิกการ์ด → `setEmpAgeCard(kind)` ตั้ง `#empAgeFilter` (คลิกซ้ำ = ยกเลิก) และ **ล้างตัวกรองแผนก + ช่องค้นหา** เพื่อให้จำนวนแถวในตารางเท่ากับตัวเลขบนการ์ด; `renderEmployeeList()` กรองอายุเฉพาะพนักงาน `is_active !== false`; การ์ดแผนก (`#empDeptGrid`) ไม่เปลี่ยน; ทดสอบด้วยข้อมูลจำลองผ่าน ยังไม่ได้ทดสอบกับข้อมูลจริง

43. **จำนวนอุปกรณ์แยกชนิดในการ์ดอายุ 5+/5 (2026-12-02, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB) — ต่อจากข้อ 6.42:** ใต้ตัวเลข "กี่คน" ของแต่ละการ์ดใน `#empAgeCards` มีช่องจำนวนอุปกรณ์ Notebook / CPU / UPS / Monitor / รวม (`DEV_ORDER` ใน `renderEmpAgeCards()`) ให้ฝ่ายจัดซื้อวางแผนสั่งซื้อ; **นับรายชิ้นตามธง `age` ของอุปกรณ์แต่ละชิ้น** (`chipData.chips[empId][].age` = `over`/`soon`) เฉพาะพนักงาน active และไม่นับชิ้นที่ไม่ทราบอายุ — จึงไม่จำเป็นต้องเท่ากับจำนวนคนบนการ์ด (คนหนึ่งนับในการ์ดตามธงที่แย่สุด แต่อุปกรณ์แต่ละชิ้นนับตามธงของตัวเอง); ช่องที่เป็น 0 แสดงจาง; ชนิดอุปกรณ์ใหม่ต้องเพิ่มใน `DEV_ORDER` ด้วย (นอกเหนือจาก 3 จุดในข้อ 6.33); ยังไม่ได้ทำ: คลิกช่องชนิดเพื่อกรองตาราง; ทดสอบด้วยข้อมูลจำลองผ่าน ยังไม่ได้ทดสอบกับข้อมูลจริง

44. **เปลี่ยนรหัสสาขา (2026-12-02, `index.html` + `dashboard.html` + `migration_branch_code_change.sql`):** Central Bangna `0051410` → **`0051406`**, Robinson Samuthprakarn `0051545` → **`0051501`** — แก้ `BRANCHES` ใน `index.html` (เรียงตามรหัสใหม่), `STORE_NAMES_ALL_344` และ `REAL_STORE_CODES` ใน `dashboard.html` (`office.html`/`main.py` ไม่มีรหัสนี้); **ข้อมูลเดิมของสองสาขาต้องล้างด้วย SQL ใน Neon เอง** — `migration_branch_code_change.sql` (STEP 1 นับจำนวน, STEP 2 ลบถาวรใน transaction: `serial_mismatches`, `scan_logs`, `unmatched_assets`, `audit_sessions`, `assets` ของรหัสเก่า + เพิ่มรหัสใหม่/เอารหัสเก่าออกจาก `branches`) ตามที่ผู้ใช้สั่ง "ลบทั้งหมดแต่ยังมีร้านอยู่ใน master" — **รันใน Neon แล้ว 2026-12-03** (ก่อนรัน scan_logs/unmatched_assets ของสองสาขา = 0 จึงรันเฉพาะส่วนที่มีข้อมูล: ลบ `audit_sessions` 1 แถว, `assets` 350 แถว, เพิ่มรหัสใหม่ 2 แถวใน `branches`, ลบรหัสเก่า 2 แถว — COMMIT สำเร็จ); ไม่ลบ `employee_holdings`/`scan_delete_logs`; ข้อมูล Asset ของรหัสใหม่นำเข้าแล้วตามข้อ 6.45

45. **นำเข้า Asset 4 สาขาจากไฟล์ฝ่ายบัญชี (2026-12-02, `migration_branch_assets_sync.sql` + เพิ่มสาขา `0054097` ใน `index.html`/`dashboard.html`) — ต่อจากข้อ 6.44:** ไฟล์ `51406_Central_Bangna.xls` (303 แถว), `51427_Paradise_Park.xls` (196), `FA_51501_RBS_Samutprakan.xls` (77), `54097_Robinson_Ratchaburi.xls` (299) รวม 875 แถว (ตรวจแล้ว: ไม่มีรหัส+ลำดับซ้ำ, รหัสที่ตั้ง/แผนก/สถานะ A/วันที่ถูกต้องทั้งหมด) — **ยึดไฟล์เป็นหลัก**; คอลัมน์ต่างจากที่ `_parse_asset_excel` อ่าน (ตามตำแหน่ง A–M) จึงไม่ใช้ปุ่ม Import ใน Dashboard แต่ใช้ SQL ที่ใส่ข้อมูลผ่านตารางพัก `tmp_branch_asset_src` (STEP 0 สร้าง → STEP 1 เทียบ/ดูตัวเลข → STEP 2 upsert ใน transaction → STEP 3 ลบตารางพัก); ชื่อสินทรัพย์ = คอลัมน์ "(อังกฤษ)" ถ้าว่างใช้ "(ไทย)" (15 แถว); **ข้อควรระวัง: `_parse_asset_excel()` ตั้ง `qr_key = asset_code + seq` (ไม่มี `SEQ`) แต่สติกเกอร์/ไฟล์ Paradise Park ใช้ `asset_code + 'SEQ' + seq` (เช่น `COM012020120002SEQ043`) — Import ผ่าน Dashboard จึงอาจสแกนไม่เจอ; SQL นี้ตั้ง qr_key ตามสติกเกอร์เอง; ยังไม่ได้แก้ `main.py` (ต้อง deploy backend → ทุกคน logout; รอผู้ใช้สั่ง)**; แถวเดิมที่ชน `(asset_code, seq)` ถูกอัปเดตตามไฟล์ แต่คง `import_batch_id` เดิม; แถวที่อยู่ใน DB แต่ไม่มีในไฟล์ **ไม่ถูกแตะ** (มีคำสั่งซ่อน `is_active=false` แบบ comment ให้เลือกใช้); **`0054097` Robinson Ratchaburi เป็นสาขาใหม่** (เพิ่มในรายการสาขา + `INSERT INTO branches` ใน SQL); **รัน STEP 2 ใน Neon สำเร็จแล้ว (ยืนยัน 2026-12-03):** `assets` ต่อรหัส 0051406=303, 0051427=196, 0051501=77, 0054097=299 (รวม 875 ตรงไฟล์), มีแถว `import_batches` `branch_sync_20261202` แล้ว (รันซ้ำจะชน `import_batches_pkey` — ไม่ต้องรันอีก); ยังไม่ได้รันชุดตรวจ `db_only`/qr_key และ `DROP TABLE tmp_branch_asset_src` (ตารางพักอาจยังค้างใน Neon)


46. **ตารางหน้า Employee: Grid แยกคอลัมน์ตามชนิดอุปกรณ์ (2026-12-04, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB):** คอลัมน์ # / ชื่อ / แผนก / **Notebook | CPU | Monitor | UPS** (หัวเทาเรียบ, คงที่ตาม `HOLDING_TYPES`) / Actions — เอา Employee ID, ตำแหน่ง, สถานะ Active ออก (ID+ตำแหน่งดูได้จาก tooltip ของชื่อและใน drawer; พนักงานปิดใช้งานแสดงเป็นแถวจางพร้อมป้าย "ปิดใช้งาน"); แต่ละเซลล์ (`empDevCell()`) = **แถวเดียวต่อคน: Serial No. + ป้ายสถานะ บรรทัดเดียว (Asset Code อยู่ใน tooltip ชี้เมาส์ที่ Serial; ถ้าไม่มี Serial แสดง Asset Code สีจางแทน)** (ตาราง `width:100%; table-layout:fixed` เต็มความกว้างจอ — คอลัมน์ # ชื่อ(min 235px) แผนก Actions กว้างคงที่ คอลัมน์อุปกรณ์แบ่งเท่ากัน ป้ายสถานะชิดขวาของเซลล์ padding 7px 12px/ฟอนต์ 13px; เคยลอง `max-content` แล้วเหลือที่ว่างขวาบนจอกว้าง ผู้ใช้ว่าไม่สวย) (ปกติ/ครบ 5 ปี/เกิน 5 ปี/ไม่พบ Asset ชี้เมาส์ดูเหตุผล; ไม่มี Serial = "ไม่มี Serial") — ถือหลายเครื่องชนิดเดียวกันซ้อนเป็นบรรทัด, ไม่มีอุปกรณ์ = เซลล์ว่าง (ไม่ใส่ขีด); chip data (`buildEmpChipData`) เพิ่มฟิลด์ `sn`/`code`; พอดี 1366px ไม่ต้องเลื่อน; **ลองแบบคอลัมน์เดียวรวมทุกชนิดแล้วผู้ใช้ต้องการ Grid แยกชนิดแบบเดิม** (ข้อติเดิมของ Grid คือป้ายสถานะห่าง Serial/ขีดเยอะ/กว้างเกิน จึงแก้ด้วยจุดสีติด Serial + เซลล์ว่าง + ความกว้างเซลล์ ~136px); ทดสอบด้วยข้อมูลจำลองเท่านั้น

47. **คลิกตัวเลขชนิดอุปกรณ์ในการ์ดอายุ 5+/5 เพื่อดูเฉพาะที่เลือก (2026-12-04, `dashboard.html` ฝั่ง client เท่านั้น) — ต่อจากข้อ 6.43:** ช่อง Notebook / CPU / UPS / Monitor / รวม ในการ์ด `#empAgeCards` เป็นปุ่มกดได้ (`setEmpDevTile(kind,type)`, state `empDevSel`; ช่องที่เป็น 0 กดไม่ได้) — กดแล้วตั้ง `#empAgeFilter` เป็นกลุ่มนั้น ล้างแผนก/ค้นหา และ **ตารางโชว์เฉพาะพนักงานที่มีอุปกรณ์ชนิด+อายุนั้น และแสดงเฉพาะอุปกรณ์ที่ตรงกัน** (`devPick()`; ช่องอื่นว่าง); ข้อความ `#empResultCount` บอกว่ากำลังแสดงเฉพาะอะไร; กดตัวเลขเดิมซ้ำ/กดหัวการ์ด/เปลี่ยนตัวกรองอายุ = ยกเลิก; การ์ดเปลี่ยนจาก `<button>` เป็น `<div>` (หัวการ์ด `.eac-main` กดกรองทั้งกลุ่มเหมือนเดิม); ทดสอบด้วยข้อมูลจำลองเท่านั้น


48. **`inputmode="none"` ทำให้เครื่องสแกนสแกนไม่ได้ + ปุ่มซ่อนแป้นพิมพ์แบบเลือกเอง (2026-12-09, `index.html`):** หลัง merge ข้อ 6.38 เครื่อง Urovo หน้างานสแกนบนหน้า store ไม่ได้ (พิมพ์เองได้) ขณะที่ `office.html` (ไม่มี `inputmode`) สแกนได้ — เทียบโค้ดรับค่าจากเครื่องสแกน (`initUrovoScanner`, `scan()`, `correctScanValue()`) ของสองหน้าแล้วเหมือนกัน ต่างกันเฉพาะ `inputmode`; **เอา `inputmode="none"` ออกจากช่อง `#mc` เป็นค่าเริ่มต้นแล้ว** (ห้ามใส่กลับเป็นค่าเริ่มต้น); `setKeyboard(hide)` ใส่ `inputmode="none"` เฉพาะเมื่อผู้ใช้กดปุ่ม `#kb-toggle` (เครื่องที่ไม่ใช้เครื่องสแกน), ไม่มีการปิดแป้นพิมพ์อัตโนมัติหลัง Enter/Search แล้ว; **หลังแก้ ผู้ใช้ยังสแกนไม่ติดอีกช่วงหนึ่งเพราะเครื่องค้างหน้าเก่าในแคช (ล้างแคช + login ใหม่ถึงหาย) → ดูข้อ 6.51**; อาการ "สแกนใกล้ๆ ไม่ติด ต้องห่างๆ" เป็นเรื่องของแคชเก่า/ป้ายไม่ใช่โค้ด (หายหลังล้างแคช); ยังไม่เคยทดสอบ `inputmode` กับเครื่อง Urovo จริงก่อน merge — ครั้งหน้าที่แตะช่อง `#mc` ต้องทดสอบกับเครื่องจริงก่อน merge เข้า `main`

49. **Scan Log: ปัดไปทางซ้ายเพื่อลบ (2026-12-09, `index.html` เท่านั้น):** แถวใน `renderLogList()` ห่อด้วย `.sw` (ปุ่มแดง `.sw-del` "🗑 ลบรายการนี้" อยู่ด้านหลัง, แถวจริงคือ `.sw-fg` ที่ `translateX` ได้ 0..−112px) — ตัวจัดการปัด `initLogSwipe()` ใช้ pointer events ผูกที่ `#log-list` ครั้งเดียว (`bindLogSwipe()` เรียกใน `showLog()`), ปัดเกิน 48px ปุ่มค้างเปิด ไม่ถึงเด้งกลับ, แตะแถวที่เปิดเพื่อปิด, ปัดแถวอื่นแล้วแถวเดิมปิดเอง, ปุ่มแก้ไข (✏) ยังใช้ได้; กดลบเรียก `deleteEntry(i)` เดิม (confirm + `DELETE /scans` + ลบจากเครื่อง; session ปิดงานแล้วลบไม่ได้); **ทดสอบกับเมาส์ในเบราว์เซอร์จำลองเท่านั้น ยังไม่ได้ทดสอบด้วยนิ้วบนเครื่อง Urovo จริง**; `office.html` ไม่มี

50. **ปุ่มยกเลิกเมื่อสแกนผิดป้าย (2026-12-09, `index.html` เท่านั้น):** พฤติกรรมหลังสแกน (ข้อ 6.37) — COM ที่ master มี Serial / ของทั่วไป: `showAssetResult()` ขึ้นการ์ด COMPLETE และ `commit()+queueScanLog('matched')` **ทันที** (SAVE & NEXT เก็บแค่รูป/หมายเหตุเพิ่ม); COM ที่ไม่มี Serial: การ์ดเหลือง `rSerialMissing` ยังไม่บันทึกจนกด SAVE SERIAL — เพิ่ม `cancelScan(k, committed)`: การ์ดเหลืองมีปุ่ม "✕ ยกเลิก — สแกนผิดป้าย (ไม่บันทึก)" (`committed=false` แค่ปิดการ์ด), การ์ด COMPLETE มีปุ่ม "↩ สแกนผิด — ยกเลิกรายการนี้" (`committed=true` เรียก `deleteEntry(idx, true)` ข้าม confirm แล้วปิดการ์ด) → ทั้งคู่ `hideR()` + `focusScanner()` พร้อมสแกนใหม่; `deleteEntry(idx, skipConfirm)` ปัจจุบันคืน `true/false` และ **เอารายการนั้นออกจาก `scanQueue` ก่อนลบ** (เว้นตัวที่กำลังส่งอยู่ถ้า `isSyncing`) กันรายการที่ลบถูกส่งตามหลังแล้วโผล่กลับ — ถ้ารายการอยู่ระหว่างส่ง (in-flight) ตอนกดลบยังมีโอกาสโผล่กลับได้ (ยังไม่ได้แก้); การสแกนป้ายใบอื่นต่อทันทีจะแทนที่การ์ดเหลืองโดยไม่บันทึก แต่รายการ COMPLETE ที่สแกนผิดจะค้างใน log ต้องกดปุ่ม ↩ หรือปัดลบ; `office.html` ไม่มี

51. **ระบบเช็กเวอร์ชันอัตโนมัติ กันเครื่องหน้างานค้างหน้าเก่าในแคช (2026-12-09, ทั้ง 3 หน้า + `version.json`):** GitHub Pages ให้เบราว์เซอร์แคชหน้า .html ได้ราว 10 นาที และเครื่องหน้างานที่เปิดค้างอาจใช้หน้าเก่านานกว่านั้น (เป็นสาเหตุที่ผู้ใช้สแกนไม่ติดหลังแก้ ข้อ 6.48) — เพิ่ม `<script>` ก่อน `</body>` ของ `index.html`/`office.html`/`dashboard.html` ที่ฝัง `APP_VERSION` และเรียก `fetch('version.json?t=…', {cache:'no-store'})` ตอนโหลดหน้า, ตอนกลับมาเปิดแอป (`visibilitychange`) และทุก 5 นาที; ถ้าเลขไม่ตรง — **อยู่หน้า Login** (`#sl` active / `#loginOverlay` แสดงอยู่) จะ `location.replace(path + '?v=<เลขใหม่>')` เอง, **ระหว่างใช้งาน** ขึ้นแถบ `#upd-bar` "มีเวอร์ชันใหม่ของระบบ [อัปเดต]" (ไม่รีโหลดกลางสแกน); กันรีโหลดวนด้วย `sessionStorage` `upd_<เลข>` (สูงสุด 2 ครั้ง/เวอร์ชัน); ⚠️ **กฎที่ต้องทำทุกครั้งที่ deploy (แก้หน้าเว็บ .html ใดๆ ก็ตาม): เปลี่ยนเลขเวอร์ชัน `APP_VERSION` ใน `index.html`, `office.html`, `dashboard.html` และ `version.json` ให้เป็นเลขเดียวกัน (รูปแบบ `YYYY-MM-DD.N`, ปัจจุบัน `2026-12-11.3`)** — ถ้าลืม เครื่องหน้างานจะไม่รู้ว่ามีของใหม่; เครื่องที่ค้างหน้าเก่าก่อนมีระบบนี้ต้องล้างแคช/เข้าลิงก์ใหม่ **ครั้งเดียว** ถึงจะเริ่มอัปเดตเองได้; ช่วงหน่วงสูงสุดราว 5 นาทีสำหรับเครื่องที่เปิดค้าง; ทดสอบในเบราว์เซอร์จำลองเท่านั้น (เลขตรง/ใหม่ตอน Login/ใหม่ตอนใช้งาน) ยังไม่ได้ทดสอบกับ GitHub Pages จริงและเครื่อง Urovo

52. **Store Scan: ระบุจำนวน (Qty) ต่อการสแกน 1 ครั้ง + ตัด Master อัตโนมัติ (2026-12-10, `index.html`/`dashboard.html`/`main.py` + `migration_scan_qty.sql`, `migration_scan_auto_cover.sql`):** กติกา — สแกนนับเป็น **1 เสมอ**; ถ้ามีมากกว่า 1 ให้ใส่ช่อง Qty (แสดงในการ์ด matched ทุกใบ) แล้วกด SAVE & NEXT → `PATCH /scans` ส่ง `scanned_qty`/`qty_confirmed` (1–100000) ไม่ใช่ POST ซ้ำ; **เกิน Master ไม่บล็อก บันทึกแล้วติดธง**; ธงคำนวณตอนอ่าน: over = `scanned_qty > master_qty`, unconfirmed = `master_qty>1 AND qty_confirmed=false` (ป้าย "ควรมี N"/"ยังไม่ยืนยันจำนวน"); คอลัมน์ใหม่ `scan_logs.scanned_qty INTEGER NOT NULL DEFAULT 1 CHECK>0`, `scan_logs.qty_confirmed BOOLEAN NOT NULL DEFAULT FALSE`; **Master ที่เก็บ 1 แถวต่อ 1 ชิ้น (`asset_code` เดียวกัน, `SEQ000`…`SEQnnn`, ป้าย QR ติดชิ้นเดียว):** ถ้า Master `qty<=1` และสแกน qty = N>1 → backend (`_auto_cover_sync` ใน `main.py`) สร้าง `scan_logs` ลูก N−1 แถวบน asset พี่น้อง (`asset_code` + `location_code` เดียวกัน, active, ยังไม่ถูกสแกนในสาขา+วันเดียวกัน, เรียง `seq` น้อย→มาก) โดยผูก `auto_from_scan_id` → แถวแม่ (FK `ON DELETE CASCADE`); ลด qty = ลบลูกที่ SEQ สูงสุดก่อน (บันทึก `scan_delete_logs`), ลบแม่ = ลบลูกทั้งหมด (audit เช่นกัน; `DELETE /scans` คืน `deleted_auto_keys`, `hq_delete_scan` ลบลูกด้วย), ลูกไม่ขยายต่อ, Master `qty>1` ใช้พฤติกรรมเดิม (เทียบจำนวนเฉยๆ); `PATCH /scans` คืน `{ok, scan_id, auto:[{qr_key,name}], removed:[...], short:n}` (`short` = จำนวนที่ Master มีแถวไม่พอจะตัด); `GET /sessions/{id}/scans`, `/hq/scans`, `/hq/assets` คืน `scanned_qty, qty_confirmed, master_qty, auto_from_scan_id` (`/hq/assets` มี `auto_count`); หน้าสแกน: บรรทัดใต้ความคืบหน้า **"สแกนตรง N · ตัดอัตโนมัติ M"** (`AUTO_KEYS`, `getProgress()` คืน `auto`/`direct`) — **อย่าเพิ่มบรรทัด "นับได้รวม X ชิ้น" กลับ เพราะนับซ้ำ (qty แม่ + ลูก)**; Dashboard: `qtyCellHtml()` แสดง "นับได้ /ควรมี", `×N` สีน้ำเงินที่แถวแม่ (แดง "(ตัด K)" ถ้า Master ไม่พอ), `1 auto` ที่แถวลูก, export มีคอลัมน์ Counted Qty; ⚠️ **ค่า `assets.qty` จากการ import ERP เคยถูกตั้งเป็น 2.0 ทุกแถวผิดๆ — เชื่อไม่ได้เต็มที่ ถ้าเห็นแถว Master qty>1 ผิดปกติให้ตรวจ `SELECT qty, COUNT(*) FROM assets WHERE COALESCE(is_active,true) GROUP BY qty`**; backfill ข้อมูลสแกนเก่าด้วย SQL ครั้งเดียว (ทำแล้วกับสาขา `0051406`: สแกนตรง 39 + ตัดอัตโนมัติ 215 = 254) — ไฟล์ backfill ไม่ได้เก็บใน repo; ทดสอบ logic ด้วย Postgres 16 ชั่วคราว 14 กรณีผ่าน (qty20→ลูก 19, ลด qty, idempotent, ข้ามแถวที่สแกนแยก, Master ไม่พอ, cascade, audit)

53. **ทรัพย์สินไม่มีรหัส/QR → ส่งถึง HQ จริง (2026-12-10, `index.html`):** เดิม `submitNoQR()` เก็บแค่ใน memory (`noQRList`) ไม่เคยส่ง backend → กด REPORT TO HQ แล้ว Dashboard ไม่มีข้อมูลและหายหลังรีโหลด; แก้เป็น async: อัปโหลดรูป (`uploadToCloudinary`) แล้ว `saveUnmatched('NOQR-'+ts, {serial_no, name, remark:'ไม่มีป้าย QR — ขอให้ HQ ออกป้าย'+(location?' · ตำแหน่ง: '+location:''), photo_url})` → `POST /unmatched` (HQ เห็นในหน้า Unmatched โดย `qr_key` ขึ้นต้น `NOQR-`); `noQRList` ถูกเก็บ/กู้ใน `saveSession`/`restoreSession`; `openNoQR` ล้าง file input; **ต่อมา (2026-12-10 บ่าย, APP_VERSION .11):** หน้าสแกนดึงรายการ NOQR กลับจากเซิร์ฟเวอร์ผ่าน `GET /sessions/{id}/unmatched` (สาขา+วันเดียวกัน ไม่รวม rejected/ที่มีใน Master) ใน `syncNoQRFromDB()` — กันตัวเลข "ไม่มี QR" กลับเป็น 0 หลัง login ใหม่/ปิดงานแล้วเปิดใหม่; Dashboard หน้า Store มีแถบ "🏷 ไม่มี QR / ➕ เพิ่มนอก Master n รายการ →" (`renderStoreExtrasStrip`, `goToUnmatchedForStore`) กดไปหน้า "ไม่พบใน Master" กรองสาขา+`NOQR-`; `/hq/unmatched` คืน `branch_id = COALESCE(b.id, s.branch_id, ua.branch_id)` กันสาขาว่างทำให้รายงาน Excel ไม่ดึงรายการ

54. **Export Excel ของสาขา Store = รายงาน Bata 2 ชีต (2026-12-10, `branch_audit_export.py` ใหม่ + `dashboard.html` + 1 บรรทัดต่อท้าย `main.py`):** ปุ่ม "Export Excel (รายงานสาขา)" ในหน้า Store ส่ง **ข้อมูลทั้งสาขา (ไม่สนตัวกรองบนหน้าจอ)** ไป `POST /hq/export/branch-audit` (hq_admin เท่านั้น, ไม่แตะ DB — frontend ส่ง `rows` ของ Master + `extras` จาก `/hq/unmatched` ที่ `branch_id` ตรงสาขา, ไม่ rejected, ไม่ `exists_in_master`; `kind=noqr` เมื่อ `scanned_qr` ขึ้นต้น `NOQR-` ไม่งั้น `extra`) แล้ว backend ใช้ openpyxl สร้าง **ชีต "สรุปสาขา"** (การ์ด Master / นับแล้ว / ค้างนับ / ชิ้นที่นับได้จริง / เพิ่มนอก Master / ไม่มี QR / Serial ไม่ตรง / ชำรุด, แถบความคืบหน้า, สรุปแยกหมวดตาม 3 ตัวแรกของ Asset Code, รายการค้างนับจัดกลุ่มตามรหัส, รายการระบุจำนวนหลายชิ้น + แจ้ง "Master ไม่พอ", รายการเพิ่มนอก Master, ไม่มี QR, ช่องลายเซ็น) และ **ชีต "รายละเอียดการนับ"** (ทุกแถว + วิธีนับ สแกนตรง/ตัดอัตโนมัติ, แถวเพิ่มนอก Master/ไม่มี QR ต่อท้าย, ฟิลเตอร์/freeze/พิมพ์ A4); **"ชิ้นที่นับได้จริง" = ผลรวม Counted ของแถวที่สแกนตรงเท่านั้น (ไม่รวมแถว auto กันนับซ้ำ)**; Office (`0099999`,`0099993`) ยังใช้ Export Excel แบบเดิม (`/hq/export/excel`), Export CSV ยังตามตัวกรองบนหน้าจอเหมือนเดิม; ทดสอบด้วยข้อมูลจากไฟล์ CSV จริงของสาขา 0051406 (แปลงเป็น PDF ดูหน้าตา) + TestClient ยังไม่ได้ทดสอบกับ Railway จริง

55. **ปิดงานแล้วล็อกเครื่องสแกน + HQ เปิดรอบตรวจใหม่ (2026-12-10, `main.py`/`index.html`/`dashboard.html` + `migration_session_reopen_log.sql`):** `POST /sessions` — ถ้าสาขา+วันนั้นมี session `done` และไม่มี session ที่ยังเปิดอยู่ จะ **ไม่สร้าง session ใหม่** แต่คืน `{session_id, closed:true, status:"done"}` (กันเหตุการณ์ session ว่างเกิดตอน login หลังปิดงาน เช่น id 240); เครื่องสแกน (`applyClosedUI()`/`applyOpenUI()`/`syncSessionStatus()` ซิงก์ทุกครั้งที่ `syncProgressFromDB`) ขึ้น "ปิดการตรวจนับแล้ว" ปุ่มปิดงานสีเทา, ช่องสแกน/ปุ่ม Scan/ปุ่มไม่มีรหัสกดไม่ได้, `scan()` และ `openNoQR()` ถูกบล็อก (ดูอย่างเดียว); **HQ เปิดรอบ: ปุ่ม "🔓 เปิดรอบตรวจใหม่" ที่หน้า Store ของ Dashboard (เฉพาะสาขาที่ session ล่าสุด `done`) → `PATCH /hq/sessions/{id}/reopen` {reason} (hq_admin เท่านั้น, ต้องมีเหตุผล ≥3 ตัวอักษร)** ตั้ง session เดิมกลับเป็น `on_process` + `closed_at=NULL` (ผลสแกนเดิมอยู่ครบ ไม่นับเป็น "รอบที่ 2") แล้วบันทึกลงตาราง `session_reopen_logs` (session_id, branch_id, reopened_by, reason, reopened_at); เครื่องสแกนที่เปิดค้างอยู่จะปลดล็อกเองภายใน ~30 วินาที (ขึ้น toast "HQ เปิดรอบตรวจให้สแกนต่อแล้ว"); วันถัดไปที่ login จะได้ session/รอบใหม่ตามปกติ (`audit_date` ใหม่); ⚠️ **ต้องรัน `migration_session_reopen_log.sql` ใน Neon ก่อน** ไม่งั้นปุ่มเปิดรอบจะ error (ส่วน login/ล็อกเครื่องไม่ต้องใช้ตารางนี้); ยังไม่ได้บล็อกที่ `POST /scans` ฝั่ง backend (ล็อกที่ UI เท่านั้น — แอปเวอร์ชันเก่าที่ค้างอยู่ยังสแกนเข้า session ที่ปิดแล้วได้); ทดสอบ logic ด้วย Postgres 16 ชั่วคราว (login/ปิด/login ซ้ำ/เปิดรอบ/สิทธิ์/วันถัดไป) ผ่าน

56. **Export หน้า Employee (2026-12-11, `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ `main.py`/schema/DB):** ปุ่ม `⬇ Export ▾` (`#empExpBtn`, เมนู `#empExpMenu`, `toggleEmpExportMenu()`; คลิกนอกเมนูปิดเอง) อยู่ระหว่าง Refresh กับ Import ใน toolbar หน้า Employee — **2 ตัวเลือก (2026-12-11.3 เอา CSV ออกตามที่ผู้ใช้สั่ง เหลือ Excel อย่างเดียว):** Excel × `all` (พนักงานทั้งหมดที่โหลดมา รวมที่ปิดใช้งาน ไม่สนตัวกรอง) / `filtered` (ตามตัวกรองบนจอ: ค้นหา/แผนก/อายุ/ตัวเลขชนิดอุปกรณ์บนการ์ด 5+/5 — ถ้าเลือกตัวเลขบนการ์ด จะส่งออกเฉพาะอุปกรณ์ที่ตรงกัน เหมือนตาราง) → `exportEmployees(scope)`; **Excel (.xlsx) 2 ชีต (ทั้ง ExcelJS แบบมีสไตล์ และ SheetJS แบบสำรองให้ข้อมูลชุดเดียวกัน):** "พนักงาน" (1 คน = 1 แถว: #, Employee ID, ชื่อ, ตำแหน่ง, แผนก, สถานะพนักงาน, คอลัมน์ Notebook/CPU/Monitor/UPS = `Serial (สถานะ)` หลายเครื่องคั่นบรรทัดในเซลล์, จำนวนอุปกรณ์, เกิน 5 ปี, ครบ 5 ปีในปีนี้) และ "รายการอุปกรณ์" (1 อุปกรณ์ = 1 แถว: Employee ID, ชื่อ, แผนก, ชนิด, รุ่น, Serial, Asset Code, สถานะ — ใช้ฟิลเตอร์/Pivot ต่อได้); ชื่อไฟล์ `Employee_Assets_{all|filtered}_YYYY-MM-DD.xlsx`; ถ้าทั้ง ExcelJS และ SheetJS โหลดไม่ได้จะแจ้งให้ลองใหม่เมื่อมีอินเทอร์เน็ต; **refactor:** ตัวกรองรายชื่อแยกเป็น `empFilteredList(chipData)` ใช้ร่วมกันระหว่าง `renderEmployeeList()` กับ Export (ถ้าแก้เงื่อนไขกรอง แก้ที่ฟังก์ชันนี้ที่เดียว); `buildEmpChipData()` เพิ่มฟิลด์ `model` ใน chip; สถานะอุปกรณ์ในไฟล์ = ปกติ / ครบ 5 ปีในปีนี้ / เกิน 5 ปี / ไม่พบ Asset (ตามชิปบนจอ); **ข้อจำกัด:** ข้อมูลมาจากสิ่งที่โหลดในหน้าเว็บ (ต้องโหลด Asset Summary ให้เสร็จก่อน ไม่งั้นสถานะเป็น "ไม่พบ Asset" ชั่วคราวเหมือนชิปแดง ดูข้อ 6.27); ทดสอบด้วยข้อมูลจำลองใน Playwright (เมนู 2 ตัวเลือก, xlsx 2 ชีต, render ผ่าน LibreOffice) ผ่าน **ยังไม่ได้ทดสอบกับข้อมูลพนักงานจริง 84 คน/ยังไม่เห็นหน้าตาปุ่มบนจอจริง**; **Excel แบบฟอร์ม Bata ขาว-แดง (2026-12-11.2):** ไฟล์ .xlsx สร้างด้วย **ExcelJS 4.4.0** (lazy-load จาก cdnjs ตอนกด Export ครั้งแรก, `loadExcelJS()`; ถ้าโหลดไม่ได้ถอยไปไฟล์ SheetJS ธรรมดา `exportEmployeesPlainXlsx()`) — `exportEmployeesStyledXlsx()`: แถบหัวแดง + โลโก้ `assets/bata_logo_white.png`, การ์ดตัวเลข 5 ใบ, หัวตารางแดง, แถวสลับสี, สีสถานะอุปกรณ์ (ปกติเขียว/ครบ 5 ปีส้ม/เกิน 5 ปีม่วง/ไม่พบแดง), แถวรวม, A4 แนวนอน + footer; **ไม่มี CSV แล้ว (ลบโค้ดทิ้ง; `toCSV`/`downloadFile` ยังใช้ที่อื่น)**; **ประวัติ commit:** `da4ef7e` (Export Excel/CSV, .1) → `a0b123e` (Excel ฟอร์ม Bata, .2) → `ed31bd8` (เอา CSV ออก, .3) merge เข้า `main` แล้วทั้งหมด; ฟอนต์ในไฟล์ใช้ Tahoma/Consolas (ถ้าเครื่องไม่มีจะถูกแทนที่อัตโนมัติ); โลโก้โหลดจาก `assets/bata_logo_white.png` ตอน Export (ถ้าโหลดไม่ได้ ไฟล์ยังออกแต่ไม่มีโลโก้)
57. **สาขาใหม่ + รายงานเปรียบเทียบจำนวน (2026-12-14):** เพิ่ม `0052013` Big C Hangdong และ `0052027` Lotus Chiangrai ใน `BRANCHES` (`index.html`) และ `STORE_NAMES_ALL_344`/`REAL_STORE_CODES` (`dashboard.html`); ข้อมูล Asset เดือน 12/2026 จำนวน 293 แถว นำเข้า Neon แล้วด้วย SQL (batch `fa_202612` ไม่ใช้ปุ่ม Import ดูข้อ 45); `branch_audit_export.py`: ตารางระบุจำนวนหลายชิ้นเปลี่ยนเป็นเทียบต่อรหัสสินทรัพย์ (ไม่รวม SEQ) คอลัมน์ ตามทะเบียน / นับได้ / ส่วนต่าง / ผลตรวจ = `ครบตามทะเบียน` / `ไม่ครบ — ยังไม่พบ N ชิ้น` / `เกินทะเบียน N ชิ้น` (ของเดิม "ตรงกับ Master" ตรวจแค่นับเกิน); ชื่อไฟล์ export เป็น `store-audit-…`; `APP_VERSION` → `2026-12-14.1`
58. **Import จาก System Pro: Asset ใหม่ + Write-off (2026-12-14, `systempro_import.py` ใหม่ + `main.py` + `dashboard.html`, ไม่ต้องรัน migration):** ปุ่ม Import เดิมเปลี่ยนเป็น `POST /hq/assets/systempro/preview|confirm` (hq_admin) อ่านคอลัมน์ตามชื่อหัว (รายงานจัดกลุ่ม/ตารางเรียบ), แถวมีเลขที่จำหน่าย = write-off; ต้องมีคอลัมน์ `ลำดับ`; ถ้ามี Grand Total ต้องตรง; คีย์ (รหัส, ลำดับ), `qr_key` = รหัส+`SEQ`+ลำดับ; ของเดิมข้าม ไม่เขียนทับ; write-off ตั้ง `status=disposed` + `write_off_remark` มี `[wo:<batch>]` (Undo batch คืนสถานะ); จำนวนไม่ตรง/คนละสาขา/สแกนที่อื่นหรือสแกนหลังวันจำหน่าย = ให้ HQ ติ๊กเลือกเอง; เพิ่มสาขา `0052021`, `0053001`, `0054096`, `0054098`; endpoint `/hq/assets/import/*` เดิมยังอยู่แต่หน้าเว็บไม่เรียกแล้ว
59. **หน้า Asset Summary เป็นจุดทำงานหลักของ เพิ่ม Asset / Import / Write off (2026-12-14, `main.py` + `dashboard.html`, ไม่ต้องรัน migration):** ปุ่ม Import และ + Add Asset อยู่ในหน้า Asset Summary; เพิ่มทีละรายการผ่าน `POST /hq/assets` (hq_admin; `qr_key` = รหัส+`SEQ`+ลำดับ, ของที่มีแล้วตอบ 409, บันทึก `import_batches` ชื่อ `Add Asset …`) — ฟอร์มเดิมที่ไม่บันทึกจริงถูกลบแล้ว; เมนู ⋮ มี "Write off"; Write off ใน drawer ใช้ `POST /hq/assets/{id}/write-off` **ทุกกรณีรวมรายการที่สแกนแล้ว** (แทนที่ข้อ 16 ที่ให้ใช้ `PATCH /hq/scans`) ยังไม่มีปุ่มยกเลิก; แถบ Undo import ย้ายมาอยู่เหนือทุกหน้า; ปุ่ม Duplicate (ไม่บันทึกจริง) และ Delete (ลบเฉพาะผลสแกน ไม่ได้ลบ asset) ในเมนู ⋮ ยังเป็นแบบเดิม
60. **เรียงคอลัมน์ + เลือกจำนวนแถวใน Asset Summary (2026-12-14, `dashboard.html` ฝั่ง client เท่านั้น):** กดหัวคอลัมน์ น้อย→มาก / มาก→น้อย / กลับลำดับเดิม (เรียงทั้งรายการที่กรองแล้วก่อนแบ่งหน้า; Export ได้ลำดับเดียวกัน; ค่าว่างอยู่ท้ายเสมอ); เลือกได้ 25/50/100/200 แถว ค่าเริ่มต้น 50 จำใน `localStorage` คีย์ `asPageSize` (แทนที่ 25 แถวตายตัวของข้อ 39)

61. **ระบบ Store Asset Survey (2026-12-12, โฟลเดอร์ `survey/` + `survey_api/` ใน repo นี้ — แยกจาก Fix Asset ทั้งหมด ยังไม่ได้ deploy):** สาขาถ่ายรูปป้าย Serial อุปกรณ์ POS (All in One / Scanner / Printer TM-80 / Cash Drawer / UPS) เพื่อจับคู่กับ `assets` และติดตามอายุอุปกรณ์ รีเช็กปีละ 2 รอบ; สเปกเต็มอยู่ใน claude.ai Project "fixasset-bata" (`claude/store-survey-*.md`, `claude/xcenter-store-sales-findings.md`) — ที่นี่สรุปเฉพาะที่ต้องรู้ก่อนแตะไฟล์: **อัปเดต 2026-12-14:** deploy แล้ว (Railway โปรเจกต์ `unique-gratitude` service ติดตาม branch `staging`, Root Directory `/survey_api`; หน้าเว็บ `fixasset.batathai.com/survey/` เสิร์ฟจาก `main`); `survey_submissions.serial_norm` เป็น **generated column** (`survey_norm(serial_confirmed)`) ห้าม UPDATE ค่าตรงๆ (เคยพัง 500 `GeneratedAlways`); หน้าสาขามีปุ่ม "ดูตัวอย่างป้าย" + รูปตัวอย่าง 5 ชนิดใน `survey/assets/guides/` (เบลอเลขจริงแล้ว); ปุ่ม "ลบรอบ" ในหน้า HQ → `DELETE /hq/rounds/{id}` (editor; ลบได้เฉพาะรอบที่ไม่ได้เปิดอยู่และสาขายังไม่กรอกข้อมูลจริง ลบแถวร่างเปล่าพร้อมกัน, บันทึก audit) ต้องรัน `survey_api/migration_006_survey_app_delete_rounds.sql` (GRANT DELETE) ก่อน; รูปเก็บที่ Cloudinary โฟลเดอร์ `store-survey/<สาขา>/<รอบ>/`

---

## 7. วิธีรัน / Build / Deploy

โปรเจกต์นี้ **ไม่มี build step** และไม่มี local dev server แบบ hot-reload พิเศษ

### รัน Backend ในเครื่อง (local)
```bash
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
Environment variables ที่ backend ต้องการ:
- `DATABASE_URL` — connection string ของ Neon Postgres
- `CLOUDINARY_CLOUD_NAME`, `CLOUDINARY_API_KEY`, `CLOUDINARY_API_SECRET` — สำหรับ endpoint ลบ/อัปโหลดรูปฝั่ง HQ เท่านั้น

### รัน Frontend ในเครื่อง (local)
เปิด `index.html`/`office.html`/`dashboard.html` ตรงๆ ในเบราว์เซอร์ได้ แต่ต้องแก้ตัวแปร `API`/`API_BASE` ให้ชี้ไปที่ backend ที่รันอยู่ก่อนเสมอ — **ถ้าเปิดผ่าน `file://` โดยตรง จะโดน CORS บล็อก (origin `null` ไม่อยู่ใน allow list) ให้รันผ่าน local server แทน เช่น `python3 -m http.server 8000` แล้วเปิด `http://localhost:8000/...`**

### Deploy Backend (Railway)
1. Push โค้ดขึ้น branch `main` ของ repo นี้ → Railway auto-deploy (ตั้งค่าไว้แล้วผ่าน `railway.toml`)
2. **ถ้าโค้ดใหม่อ้างถึง column/ตารางใหม่ ต้องรัน SQL migration ใน Neon SQL editor ก่อน push เสมอ แล้วต้องยืนยันว่ารันสำเร็จจริง** (เช่น `SELECT` เช็คว่า column/ตารางมีอยู่จริง) — ห้ามข้ามขั้นตอนนี้
3. ตรวจสอบว่า deploy สำเร็จ: `GET /health` ควรคืน `{"status":"ok","assets_in_db":...}`, `GET /docs` แสดง Swagger UI
4. ถ้าเป็นฐานข้อมูลใหม่ (ครั้งแรก) ต้องรัน schema ทั้งหมดจาก `docs/database.md` ก่อน แล้วรัน user-seeding script (ดู Section 9 — Archive สำหรับโค้ดเต็มของ `seed_users.py` เดิม)

### Deploy Frontend (GitHub Pages — repo นี้เอง)
- Push `index.html` / `office.html` / `dashboard.html` ขึ้น branch `main` → GitHub Pages serve อัตโนมัติที่ `https://fixasset.batathai.com`
- **ต้อง fetch ไฟล์กลับมาจาก GitHub เพื่อ verify เนื้อหาหลัง push ทุกครั้ง** (ดูเหตุผลในข้อ 6.10)

### Health Check
| สิ่งที่เช็ค | URL |
|---|---|
| API ทำงานหรือไม่ | `https://bata-asset-api-production.up.railway.app/health` |
| Endpoint ทั้งหมด (Swagger) | `https://bata-asset-api-production.up.railway.app/docs` |
| Scanner App (สาขา) | `https://fixasset.batathai.com/` |
| Office Scan App | `https://fixasset.batathai.com/office.html` |
| HQ Dashboard | `https://fixasset.batathai.com/dashboard.html` |

### Login ทดสอบ
| Employee ID | Password | Role |
|---|---|---|
| `Acc01` / `Acc02` | `bata1234` | Account |
| `Audit01` | `bata1234` | auditor |
| `Admin01` | `admin999` | hq_admin |

---

## 8. Changelog

- **2026-07-18** — สร้างไฟล์นี้ครั้งแรก, ลบเอกสารล้าสมัยออกจาก `docs/`
- **2026-07-20** — เพิ่ม Bata Loading popup, คอลัมน์ Serial ใน Overview, filter คลิกได้ในหน้า Summary
- **2026-07-21** — เพิ่มฟีเจอร์ Office Asset Scan เวอร์ชันแรก (`office.html`, คอลัมน์ `department` แบบ free text) — มีเหตุการณ์ push ทับด้วย placeholder หลายครั้งระหว่างทำ (ดู section 6.10)
- **2026-07-22/23 — Office Asset Scan v2 + ระบบพนักงานเต็มรูปแบบ:**
  - เพิ่มตาราง `employees`, `employee_import_batches` (`migration_employees.sql`) — import จริงจากไฟล์ Excel HR แล้ว 84 คน
  - เพิ่ม endpoints: `GET /employees/department/{department}`, `GET/PATCH/DELETE /hq/employees[/{id}]`, `POST /hq/employees/import/preview|confirm`
  - แก้ `POST /scans`, `PATCH /scans`, `POST /unmatched` ให้รับ-บันทึก `assigned_employee_id`/`assigned_employee_name`
  - `office.html`: เปลี่ยนช่องแผนกจาก free text → `<select>` fixed list 11 ค่า, เพิ่ม dropdown "มอบหมายให้พนักงาน" ครบทั้ง 3 การ์ด (matched/serial-check/unmatched)
  - `dashboard.html`: เพิ่มเมนู "พนักงาน" (list/search/filter/import popup/deactivate)
  - **บั๊กใหญ่ที่พบและแก้:** `assets.department` (จาก entry 2026-07-21) ไม่เคยถูกรันจริงใน Production DB มาก่อน ทำให้ `/hq/assets` พัง 500 error โดยแสดงผลเป็น "CORS error" ที่เข้าใจผิดง่าย (ดู section 6.11 วิธี debug) — แก้แล้วด้วย `migration_office_department.sql` (รันแล้ว, เนื้อหาเก็บใน Section 9)
  - เพิ่ม CORS origins สำหรับทดสอบผ่าน local server
  - ลบ `seed_users.py`, `migration_scan_delete_log.sql`, `migration_office_department.sql` ออกจาก repo (รันเสร็จสิ้นแล้ว ไม่มีโค้ดอ้างอิงตอน runtime) — เนื้อหาเก็บสำรองไว้ที่ Section 9
- **2026-11-05 — UI Redesign: Dashboard + หน้า Login (หน้าตาเท่านั้น):**
  - `dashboard.html` UI v3 (commit `7d5f401`) → รอบ 2: ชิปสาขาพับได้, แบ่งหน้ารายการ asset, `d9c5cf1` → รอบ 3: หน้า Dashboard แบบ KPI + attention center, `d9f95ad` → ปรับแบรนด์เป็น "Bata Fix Asset", `002f97d` → แอนิเมชันการ์ดตัวเลข/วงแหวนความคืบหน้า, `46d31b5` → เอาบรรทัด URL ของ API ออกจากหน้า login, เพิ่มจุดสถานะการเชื่อมต่อ (`344928d`)
  - หน้า Login: ลองฉาก 3D CSS (กล่อง/สาขา Bata) แล้วผู้ใช้ไม่เอา เลยเอาออก (`9c1b864`) → ใช้ GIF ภาพพนักงานสแกนที่ผู้ใช้ทำมาเอง (`79e83c3`) → ใช้ GIF เดียวกันกับ `index.html`/`office.html` พร้อมจุดสถานะการเชื่อมต่อ (`faec384`) → เปลี่ยนเป็น `login_scan.webp` แบบเติมเฟรมให้เคลื่อนไหวนุ่มขึ้น (GIF เดิมกระตุก)
  - ข้อความฝั่งแดงหน้า login ของ Dashboard เปลี่ยนเป็น "ระบบตรวจนับสินทรัพย์ถาวร / Fixed Asset Audit · Bata Thailand" (ผู้ใช้ไม่ชอบสโลแกนแบบเดิม)
  - เพิ่มไฟล์ `login_scan.gif`, `login_scan.webp`, `login_scan_still.png` — **ไม่มีการเปลี่ยน `main.py`, schema หรือฐานข้อมูล**
  - Commit ก่อนเริ่มรอบนี้ (ใช้ย้อนกลับได้): `db5ef4e`; ก่อนรอบแก้ login ของแอพสแกน: `79e83c3`
- **2026-11-09 — เปลี่ยนแผนกเป็นรหัสแผนก 12 ค่า (แสดงเฉพาะรหัส):**
  - `office.html` + `dashboard.html`: `OFFICE_DEPARTMENTS` จาก 11 ชื่อ → 12 รหัส; หน้าพนักงานใน Dashboard แสดง/กรองด้วยรหัส
  - `main.py`: `employees_by_department` จับคู่ทั้ง `department_code` และ `department` (UPPER/TRIM), `departments_found` และการเรียง `/hq/employees` ใช้รหัสก่อน
  - ฐานข้อมูล: รัน `migration_department_codes.sql` แล้วใน Neon (ตรวจผลตรง: 500R=18, 600ML=4, 630=6, 640M=16, 680=1, 999CM=3, 999FI=17, 999HR=5, 999IA=7, 999IT=6, ว่าง=1) — แผนก Procurement ถูกยกเลิก (พนักงาน 1 คนเหลือเป็น "ไม่มีแผนก"), "Country Manager" → `999CM`
  - เพิ่มข้อ 6.14 เรื่องรหัสในไฟล์ HR; แก้ข้อ 5.13 เป็นรายการ 12 รหัส

- **2026-11-09 (บ่าย)** — `dashboard.html`: sidebar ซ่อนอัตโนมัติ เลื่อนเข้า/ออกเมื่อเมาส์ไปขอบซ้ายสุด (ดูข้อ 6.15) — หน้าตาเท่านั้น ไม่แตะ backend/DB
- **2026-11-12** — Write off asset ที่ยังไม่เคยสแกน: เพิ่ม `POST /hq/assets/{asset_id}/write-off` (`main.py`), `migration_asset_writeoff.sql` (รันแล้ว), และแก้ `saveDrawer()` ใน `dashboard.html` (ดูข้อ 6.16) — เดิมกด Save แล้วขึ้น toast "Asset นี้ยังไม่เคยถูกสแกน…รอเชื่อม POST /scans"
- **2026-11-12 (บ่าย)** — ย้าย location ของ asset โดย HQ (`PATCH /hq/assets/{id}/location`, `migration_asset_location_override.sql` รันแล้ว, ดูข้อ 6.17) และ Dashboard v4 (ดูข้อ 6.18)
- **2026-11-09 (บ่ายแก่)** — `dashboard.html`: ตาราง asset หน้า Overview ตัดรายละเอียดเป็นบรรทัดเดียว (`...`), เปลี่ยนหัวคอลัมน์เป็น "Dept.", ปรับคอลัมน์ Qty/Status, ขยายความกว้างเนื้อหาเต็มจอ (ดูข้อ 6.20) — หน้าตาเท่านั้น ไม่แตะ backend/DB
- **2026-11-14** — หน้า "พนักงาน": ชิปอุปกรณ์ที่ถือครอง (Notebook/CPU/Monitor เขียว/แดง) + ปุ่ม Import ถือครอง, ตาราง `employee_holdings`, endpoints `/hq/employee-holdings` (ดูข้อ 6.21)
- **2026-11-14 (เย็น)** — ปุ่ม Import เดียว + ledger การถือครอง + drawer พนักงาน + ประวัติผู้ถือใน drawer Asset (ดูข้อ 6.24) — `migration_holdings_ledger.sql` รันแล้ว (cols=17), merge เข้า main แล้ว
- **2026-11-14 (ค่ำ)** — Template นำเข้าอุปกรณ์ที่ถือครอง `template_employee_holdings.xlsx` + รองรับ .xlsx ในหน้าต่าง Import (ดูข้อ 6.25) — หน้าตา/parser ฝั่ง `dashboard.html` เท่านั้น ไม่แตะ backend/DB
- **2026-11-14 (ค่ำ 2)** — เติมเลข Asset จาก Serial ตอน Import + แก้ไข/เปลี่ยนเครื่อง/เพิ่มด้วย Serial เองใน drawer พนักงาน + `PATCH /hq/employee-holdings/{id}` (ดูข้อ 6.25–6.26)
- **2026-11-20** — `dashboard.html` แยกเมนูสาขา/พนักงานใน sidebar (หน้าตาเท่านั้น ไม่แตะ backend/DB): sidebar กลับมาแสดงชื่อเมนูเต็ม แบ่งกลุ่ม "สาขา" (Dashboard, Store (รายสาขา), สถานะสาขา, Asset Summary, ไม่พบใน Master) / "พนักงาน" / "ระบบ"; `#pageOverview` ใช้ section เดียวแต่มี 2 โหมด — `mode-dash` (`showPage('overview')` โชว์เฉพาะ `#homeDash`) และ `mode-store` (`showPage('store')` โชว์ส่วน `.ov-store-part` = รายละเอียดรายสาขา/ตาราง asset); การ์ด "แผนกไม่ตรง" และ "รหัสแผนกของ Office" ย้ายจาก Dashboard ไปบนสุดของหน้า "พนักงาน" (id เดิม `atDeptMismatch`/`snDepts`); `showPage()` เลื่อนกลับบนสุดทุกครั้งและ focus ช่องค้นหาด้วย `preventScroll` (เดิม `.focus()` ที่ `#assetSearch` ทำให้ Dashboard เลื่อนลงไปที่ส่วนแผนก/รายสาขาเอง); `goToStoreFromGrid()` และการคลิกสาขาในการ์ด "สาขาที่ยังเหลือมากที่สุด" ไปที่ `showPage('store')`; ยกเลิก sidebar แบบไอคอนล้วนของข้อ 6.18 (ข้อ 6.15 ซ่อนอัตโนมัติยังใช้อยู่)
- **2026-11-17** — ตรวจข้อมูลถือครอง/Serial เทียบรายงาน ERP: วินิจฉัยชิปแดง (ชื่อไม่ตรง/Serial ไม่ตรง/ไม่มีใน master), ตรวจโครงสร้างไฟล์ Import Asset Master และรายงาน ERP, วิเคราะห์เลขรันนิ่งที่ขาด, เติม Serial ล็อต Dell Pro14 ครบ 20 เครื่อง + 6 แถวจาก ERP ด้วย SQL ใน Neon, สรุป COM01 ที่ยังไม่มี Serial 214 แถว (ดูข้อ 6.27–6.30) — **ไม่แก้โค้ด/schema**; รอฝ่ายบัญชีอัปเดตข้อมูล ERP
- **2026-11-20 (เย็น)** — UI Redesign แดงของ `dashboard.html`: sidebar 232px/drawer, แบนเนอร์ใหม่, header, KPI + 3 แผง (ดูข้อ 6.31) — หน้าตาเท่านั้น
- **2026-11-20 (เย็น 2)** — แยกเมนู Store (เฉพาะสาขา) / Office (`009…` + `0068000`) / Employee, ลบช่องค้นหารหัสในหน้า Office (ดูข้อ 6.32) — หน้าตา+กรองฝั่ง client เท่านั้น ไม่แตะ backend/DB
- **2026-11-20 (ค่ำ)** — เพิ่มชนิดอุปกรณ์ถือครอง **UPS** (`main.py`, `dashboard.html`, `template_employee_holdings.xlsx`; ดูข้อ 6.33); หน้า Employee: การ์ดอายุ 5+/5 ที่กรอง/เรียงได้ + การ์ดแผนกไอคอน (ดูข้อ 6.32)
- **2026-11-21** — Compact layout ซูม 100% ของ `dashboard.html` (ดูข้อ 6.34) — CSS เท่านั้น ไม่แตะ backend/DB
- **2026-12-02** — `dashboard.html`: แก้ปุ่มถัดไป/ก่อนหน้าของ Asset Summary ให้แบ่งหน้าได้จริง หน้าละ 25 แถว (ดูข้อ 6.39) — ฝั่ง client เท่านั้น ไม่แตะ backend/DB
- **2026-12-02 (ค่ำ)** — `dashboard.html`: การ์ด KPI ของ Asset Summary นับตามสาขาที่เลือก (ไม่เลือก = ทั้งหมด) (ดูข้อ 6.40) — ฝั่ง client เท่านั้น ไม่แตะ backend/DB
- **2026-12-02 (เย็น)** — ลบรายการถือครองที่มอบผิดคนแบบไม่เก็บประวัติ: `DELETE /hq/employee-holdings/{id}` (`main.py`) + ปุ่ม "ลบ" ใน drawer พนักงาน (`dashboard.html`) (ดูข้อ 6.41)
- **2026-12-02 (เย็น 2)** — หน้า Employee: การ์ดอายุอุปกรณ์ 5+/5 เหลือเฉพาะจำนวนรวม คลิกเพื่อกรองตาราง (ดูข้อ 6.42) — ฝั่ง client เท่านั้น
- **2026-12-02 (เย็น 3)** — หน้า Employee: การ์ดอายุ 5+/5 เพิ่มจำนวนอุปกรณ์แยกชนิด Notebook/CPU/UPS/Monitor สำหรับวางแผนสั่งซื้อ (ดูข้อ 6.43) — ฝั่ง client เท่านั้น
- **2026-12-02 (เย็น 4)** — เปลี่ยนรหัสสาขา Central Bangna → 0051406, Robinson Samuthprakarn → 0051501 ในรายการสาขา + เตรียม SQL ล้างข้อมูลสองสาขาเดิม (ดูข้อ 6.44) — ไม่แตะ `main.py`; **ล้างข้อมูลเดิมใน Neon แล้ว 2026-12-03**
- **2026-12-02 (เย็น 5)** — เตรียม SQL นำเข้า Asset 4 สาขาจากไฟล์ฝ่ายบัญชี (875 แถว) + เพิ่มสาขา Robinson Ratchaburi `0054097` (ดูข้อ 6.45) — ไม่แตะ `main.py`; **นำเข้า Neon สำเร็จ 2026-12-03 (875 แถว)**
- **2026-12-04** — หน้า Employee: การ์ดอายุ 5+/5 กดตัวเลขแต่ละชนิดอุปกรณ์เพื่อดูเฉพาะที่เลือก (ดูข้อ 6.47); Grid แยกคอลัมน์ Notebook/CPU/Monitor/UPS แต่ละเซลล์ = Serial + สถานะ บรรทัดเดียว เอา Employee ID/ตำแหน่ง/สถานะออก (ดูข้อ 6.46) — ฝั่ง client เท่านั้น
- **2026-11-21 (บ่าย)** — Store Scan (`index.html`): ออกแบบหน้าตาใหม่ + แก้ตัวเลข Summary ไม่ตรง/ALL ASSETS SCANNED ผิดพลาด (ตัวเลขแหล่งเดียว, สถานะ Master unknown/stale, ล็อกปิดงาน, Scan Log ค้นหา/กรอง) และ Header กลางพร้อมโลโก้ Bata สีขาวทั้ง 3 หน้า (ดูข้อ 6.35–6.36) — ไม่แตะ backend/DB/Dashboard/Office
- **2026-12-02** — Store Scan (`index.html`): Computer ที่ master มี Serial ผ่านเป็น VERIFIED ทันที; Computer ที่ master ไม่มี Serial ต้องกรอก Serial จากเครื่องผ่านการ์ด `rSerialMissing` (ดูข้อ 6.37) — ไม่แตะ backend/DB/Office
- **2026-12-02 (บ่าย)** — Store Scan (`index.html`): เปลี่ยนข้อความ "รายงานไม่มี QR" เป็น "ทรัพย์สินไม่มีรหัส" (ปุ่ม/ฟอร์ม/Summary/หน้าต่างปิดงาน); แท็บ "ไม่มี QR" และข้อความอธิบายในฟอร์มยังใช้คำเดิม; `office.html` ยังไม่แก้ — **ข้อสังเกต:** `submitNoQR()` เก็บรายการในหน่วยความจำเท่านั้น ไม่ส่ง backend/ไม่อัปโหลดรูป/ไม่อยู่ใน `saveSession()` (ยังไม่แก้)
- **2026-12-02 (เย็น)** — Store Scan (`index.html`): แป้นพิมพ์ไม่เด้ง (`inputmode="none"` + ปุ่มเปิดแป้นพิมพ์), จุดสถานะเขียว/แดงแทนแถบ "Hardware scanner ready", เปลี่ยน VERIFIED → COMPLETE (ดูข้อ 6.38) — ไม่แตะ backend/DB/Office
- **2026-12-09** — Store Scan (`index.html`): เอา `inputmode="none"` ออกเพราะทำให้เครื่อง Urovo สแกนไม่ได้ + ปุ่มซ่อนแป้นพิมพ์แบบเลือกเอง (ข้อ 6.48); Scan Log ปัดซ้ายเพื่อลบ (ข้อ 6.49); ปุ่มยกเลิกเมื่อสแกนผิดป้าย (ข้อ 6.50); ระบบเช็กเวอร์ชันอัตโนมัติ `version.json` ทั้ง 3 หน้า — **ต้องเปลี่ยนเลขเวอร์ชันทุกครั้งที่ deploy** (ข้อ 6.51) — ไม่แตะ `main.py`/schema/DB
- **2026-12-10** — Store Scan: ระบุจำนวน (Qty) ต่อการสแกน + ตัด Master อัตโนมัติสำหรับ Master ที่เก็บ 1 แถวต่อชิ้น (ดูข้อ 6.52), แก้ "ทรัพย์สินไม่มีรหัส" ให้ส่งถึง HQ จริง (ข้อ 6.53), Dashboard แสดงจำนวนที่นับได้/×N/auto; backend `main.py` (PATCH /scans + helper `_auto_cover_sync`/`_delete_auto_children`), migration ใหม่ `migration_scan_qty.sql`, `migration_scan_auto_cover.sql` (**รันใน Neon แล้วทั้งคู่**); `APP_VERSION` → `2026-12-10.7`; commit `c9b1287`…`73510d3`; backfill สาขา 0051406 แล้ว; ⚠️ เครื่อง UR50 ที่ติดตั้งเป็นแอปยังค้างเวอร์ชันเก่า (ไม่เห็นช่อง Qty) — ยังไม่สรุปสาเหตุ/วิธีแก้
- **2026-12-10 (บ่าย)** — ปุ่มปิดงานบนเครื่องสแกนเป็นสีเทา "ปิดการตรวจนับแล้ว" (`applyClosedUI()`), Dashboard ข้าม session ว่างที่ถูกสร้างตอน login หลังปิดงาน (ไม่ให้บังสถานะ done), Export Excel สาขา Store เป็นรายงาน Bata 2 ชีต (ข้อ 6.54, ไฟล์ใหม่ `branch_audit_export.py` — **backend เปลี่ยน ต้องรอ Railway deploy**); `APP_VERSION` → `2026-12-10.10` · ล็อกเครื่องสแกนเมื่อปิดงานแล้ว + ปุ่ม HQ "เปิดรอบตรวจใหม่" (ข้อ 6.55, `APP_VERSION` .12)
- **2026-12-11** — หน้า Employee: เพิ่มปุ่ม Export (Excel ฟอร์ม Bata 2 ชีต, ทั้งหมดหรือตามตัวกรอง; CSV ถูกเอาออกใน .3) (ข้อ 6.56) — `dashboard.html` ฝั่ง client เท่านั้น ไม่แตะ backend/DB; `APP_VERSION` → `2026-12-11.1`; commit `da4ef7e` (staging → main)
- **2026-12-12** — เพิ่มระบบ Store Asset Survey (โฟลเดอร์ `survey/` หน้าเว็บ + `survey_api/` backend แยก; ดูข้อ 6.61) — ยังไม่แตะ `main.py`/`dashboard.html` ของ Fix Asset

---

## 9. Archive — เนื้อหาไฟล์ที่ถูกลบออกจาก repo (เก็บไว้อ้างอิง)

### 9.1 `seed_users.py` (ลบ 2026-07-23)
สคริปต์รันครั้งเดียวตอน setup ฐานข้อมูลใหม่ เพื่อสร้าง user ทดสอบเริ่มต้น + branch ตัวอย่าง

```python
"""สร้าง user สำหรับทดสอบ — รันครั้งเดียว"""
import psycopg2, hashlib, os
from dotenv import load_dotenv

load_dotenv()

USERS = [
    ("Acc01", "bata1234", "Account Team 1", "Account",  None),
    ("Acc02", "bata1234", "Account Team 2", "Account",  None),
    ("Audit01", "bata1234", "Admin Audit Team 1", "auditor",  None),
    ("Admin01","admin999", "HQ Admin",     "hq_admin", None),
]

def hash_pw(pw): return hashlib.sha256(pw.encode()).hexdigest()

conn = psycopg2.connect(os.getenv("DATABASE_URL"))
cur  = conn.cursor()

# สร้าง branch ตัวอย่าง ถ้ายังไม่มี
for branch_id in ["0054011","0099999","0068000"]:
    cur.execute(
        "INSERT INTO branches (id, name) VALUES (%s,%s) ON CONFLICT (id) DO NOTHING",
        (branch_id, f"Branch {branch_id}")
    )

for emp_id, pw, name, role, branch in USERS:
    cur.execute("""
        INSERT INTO users (email, password_hash, full_name, role, branch_id)
        VALUES (%s,%s,%s,%s,%s)
        ON CONFLICT (email) DO UPDATE SET password_hash=EXCLUDED.password_hash
    """, (emp_id, hash_pw(pw), name, role, branch))
    print(f"  ✓ {emp_id} / {pw} ({role})")

conn.commit()
cur.close()
conn.close()
print("\nSeed complete")
```

### 9.2 `migration_scan_delete_log.sql` (ลบ 2026-07-23, รันสำเร็จไปแล้วก่อนหน้านี้)
สร้างตาราง `scan_delete_logs` — audit trail ทุกครั้งที่มีการลบ scan_logs แบบถาวร

```sql
-- Migration: scan_delete_logs
CREATE TABLE IF NOT EXISTS scan_delete_logs (
  id              uuid PRIMARY KEY DEFAULT uuid_generate_v4(),
  scan_log_id     integer,
  session_id      integer,
  branch_id       text,
  asset_code      text,
  asset_name      text,
  qr_key          text,
  deleted_by      text,
  deleted_by_role text,
  source          text,
  deleted_at      timestamptz DEFAULT now()
);

CREATE INDEX IF NOT EXISTS idx_scan_delete_logs_branch  ON scan_delete_logs(branch_id);
CREATE INDEX IF NOT EXISTS idx_scan_delete_logs_session ON scan_delete_logs(session_id);
CREATE INDEX IF NOT EXISTS idx_scan_delete_logs_time    ON scan_delete_logs(deleted_at);
```

### 9.3 `migration_office_department.sql` (ลบ 2026-07-23, รันสำเร็จไปแล้ว 2026-07-23)
เพิ่มคอลัมน์ `department` ที่ `main.py` อ้างอิงมาตั้งแต่ 2026-07-21 แต่ไม่เคยถูกรันจริง (ดู section 6.4 และ 8)

```sql
-- migration_office_department.sql
ALTER TABLE assets ADD COLUMN IF NOT EXISTS department TEXT;

ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS scanned_department TEXT;
ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS dept_mismatch BOOLEAN DEFAULT false;
ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS dept_note TEXT;

ALTER TABLE unmatched_assets ADD COLUMN IF NOT EXISTS department_guess TEXT;
```
