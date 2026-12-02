-- migration_branch_code_change.sql  (2026-12-02)
-- เปลี่ยนรหัสสาขา + ล้างข้อมูลของ 2 สาขาเดิม แล้วรอ import Asset ใหม่ตามรหัสใหม่
--   Central Bangna           0051410 → 0051406
--   Robinson Samuthprakarn   0051545 → 0051501
-- ⚠️ DELETE ถาวร (ตามที่ผู้ใช้สั่ง) ย้อนกลับไม่ได้ — รัน STEP 1 ดูจำนวนก่อน แล้วค่อยรัน STEP 2
-- ⚠️ โครงสร้างจริงใน Neon อาจต่างจาก docs/database.md (id เป็น integer, branch_id เป็นรหัสสาขา text) —
--    STEP 2 อยู่ใน transaction เดียว ถ้าคอลัมน์/ตารางไหนไม่ตรง จะ error แล้วไม่ลบอะไรเลย
-- ไม่แตะ: employee_holdings (ผูกกับพนักงาน ไม่ใช่สาขา), scan_delete_logs (audit trail เดิม), users, import_batches

-- ═══ STEP 1: ดูจำนวนที่จะถูกลบ (รันก่อน อย่าเพิ่งรัน STEP 2) ═══
SELECT 'assets'           AS tbl, count(*) FROM assets            WHERE location_code IN ('0051410','0051545')
UNION ALL SELECT 'audit_sessions',  count(*) FROM audit_sessions  WHERE branch_id IN ('0051410','0051545')
UNION ALL SELECT 'scan_logs',       count(*) FROM scan_logs
          WHERE session_id IN (SELECT id FROM audit_sessions WHERE branch_id IN ('0051410','0051545'))
             OR asset_id   IN (SELECT id FROM assets WHERE location_code IN ('0051410','0051545'))
UNION ALL SELECT 'unmatched_assets', count(*) FROM unmatched_assets
          WHERE branch_id IN ('0051410','0051545')
             OR session_id IN (SELECT id FROM audit_sessions WHERE branch_id IN ('0051410','0051545'));
-- เช็คด้วยว่ารหัสใหม่ยังไม่มีข้อมูล (ควรได้ 0 ทั้งคู่)
SELECT count(*) AS new_code_assets FROM assets WHERE location_code IN ('0051406','0051501');

-- ═══ STEP 2: ลบ (รันหลังตรวจจำนวนใน STEP 1 แล้ว) ═══
BEGIN;

-- 2.1 ผลสแกนทั้งหมดที่เกี่ยวข้อง (ของ session ของสองสาขา หรือของ Asset สองสาขา — ถึงจะถูกสแกนใน session อื่น)
DELETE FROM serial_mismatches
 WHERE scan_log_id IN (
   SELECT id FROM scan_logs
    WHERE session_id IN (SELECT id FROM audit_sessions WHERE branch_id IN ('0051410','0051545'))
       OR asset_id   IN (SELECT id FROM assets WHERE location_code IN ('0051410','0051545')));
DELETE FROM scan_logs
 WHERE session_id IN (SELECT id FROM audit_sessions WHERE branch_id IN ('0051410','0051545'))
    OR asset_id   IN (SELECT id FROM assets WHERE location_code IN ('0051410','0051545'));

-- 2.2 รายการ "ไม่พบใน Master" ของสองสาขา และปลดการอ้าง Asset ที่กำลังจะลบ (ถ้าอยู่สาขาอื่น)
DELETE FROM unmatched_assets
 WHERE branch_id IN ('0051410','0051545')
    OR session_id IN (SELECT id FROM audit_sessions WHERE branch_id IN ('0051410','0051545'));
UPDATE unmatched_assets SET matched_asset_id = NULL
 WHERE matched_asset_id IN (SELECT id FROM assets WHERE location_code IN ('0051410','0051545'));

-- 2.3 session แล้วจึง Asset
DELETE FROM audit_sessions WHERE branch_id IN ('0051410','0051545');
DELETE FROM assets         WHERE location_code IN ('0051410','0051545');

-- 2.4 ตารางสาขา (ถ้ามี FK จาก audit_sessions): เพิ่มรหัสใหม่ไว้ให้ก่อน แล้วเอารหัสเก่าออก
--     ถ้าตาราง branches ในระบบจริงมีคอลัมน์ต่างจากนี้ (id, name) จะ error แล้ว rollback ทั้งหมด — แจ้งผมเพื่อปรับ
INSERT INTO branches (id, name) VALUES ('0051406','Central Bangna'), ('0051501','Robinson Samuthprakarn')
  ON CONFLICT (id) DO NOTHING;
DELETE FROM branches WHERE id IN ('0051410','0051545');

-- ตรวจผลก่อน COMMIT (ทุกค่าควรเป็น 0)
SELECT (SELECT count(*) FROM assets WHERE location_code IN ('0051410','0051545')) AS assets_left,
       (SELECT count(*) FROM audit_sessions WHERE branch_id IN ('0051410','0051545')) AS sessions_left;

COMMIT;
