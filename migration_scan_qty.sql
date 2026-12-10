-- migration_scan_qty.sql (2026-12-10)
-- Store Scan: รองรับ "จำนวน (Qty) ต่อการสแกน 1 ครั้ง"
--  - สแกนครั้งแรกนับเป็น 1 เสมอ (DEFAULT 1) ถ้ามีหลายชิ้นให้ใส่จำนวนแล้วกด SAVE & NEXT (PATCH /scans)
--  - scanned_qty   = จำนวนที่นับเจอจริง (>= 1)
--  - qty_confirmed = ผู้ใช้กดยืนยันจำนวนเอง (FALSE = ยังเป็นค่าเริ่มต้น 1)
--  - ไม่แก้ assets.qty (master) — เทียบกันตอนอ่านเท่านั้น:
--      เกิน master      : scanned_qty > assets.qty
--      ยังไม่ยืนยัน     : assets.qty > 1 AND qty_confirmed = FALSE
-- รันผ่าน Neon SQL editor (CLAUDE.md ข้อ 5.10) ก่อน deploy main.py ใหม่ — ปลอดภัยรันซ้ำได้
ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS scanned_qty INTEGER NOT NULL DEFAULT 1 CHECK (scanned_qty > 0);
ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS qty_confirmed BOOLEAN NOT NULL DEFAULT FALSE;
