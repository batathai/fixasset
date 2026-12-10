-- migration_scan_auto_cover.sql (2026-12-10)
-- Store Scan: สแกน QR 1 ดวงแล้วระบุจำนวน N → ตัด Master (verify) แถวพี่น้องให้อีก N-1 แถว
--  - auto_from_scan_id = scan ต้นทางที่ทำให้แถวนี้ถูกตัดอัตโนมัติ (NULL = สแกนจริง)
--  - ลบ scan ต้นทาง → แถวที่ตัดอัตโนมัติถูกลบตาม (ON DELETE CASCADE; แอปบันทึก scan_delete_logs ให้ก่อนลบ)
-- รันผ่าน Neon SQL editor (CLAUDE.md ข้อ 5.10) ก่อน deploy main.py — ปลอดภัยรันซ้ำได้
ALTER TABLE scan_logs ADD COLUMN IF NOT EXISTS auto_from_scan_id INTEGER REFERENCES scan_logs(id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS idx_scan_logs_auto_from ON scan_logs(auto_from_scan_id) WHERE auto_from_scan_id IS NOT NULL;
