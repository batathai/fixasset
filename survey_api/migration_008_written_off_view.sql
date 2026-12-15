-- migration_008: view เครื่อง POS ที่ ERP ตัดจำหน่ายแล้ว (สถานะ T → assets.status='disposed') ให้ Survey บอกเหตุผล "ตัดจำหน่ายแล้ว"
-- survey_register_v (เฉพาะ active) ไม่เปลี่ยน → การจับคู่/ขาด/ครบเหมือนเดิม; view ใหม่ใช้ตรวจเหตุผลเท่านั้น
-- รันใน Neon ก่อน push backend (ถ้ายังไม่รัน ระบบจับคู่ได้เหมือนเดิม แต่ไม่ขึ้นเหตุผลตัดจำหน่าย)
-- นิยามนี้ไม่บังคับให้ชื่อตรงกฎใน survey_register_map (เครื่องรุ่นเก่าอย่าง "Scanner Motolora LS-2208" ไม่มีในกฎ จึงจะหลุดถ้าบังคับ)
--   asset_type เติมให้เมื่อชื่อตรงกฎ ไม่งั้นเป็น NULL; เอาเฉพาะแถวที่มี Serial (ใช้จับคู่ด้วย Serial เท่านั้น)
-- (รันใน Neon แล้ว 2026-12-15 — ยืนยันเคส Y92JY3 / Y8PRDT)
CREATE OR REPLACE VIEW survey_written_off_v AS
SELECT a.id AS asset_id, a.asset_code, a.seq, a.name AS asset_name, a.serial_no,
       survey_norm(a.serial_no) AS serial_norm, a.location_code, survey_store_of(a.location_code) AS store_code,
       (SELECT m.asset_type FROM survey_register_map m WHERE m.is_active AND a.name ~* m.pattern ORDER BY m.id LIMIT 1) AS asset_type,
       a.purchase_date, a.status, a.write_off_reason, a.write_off_remark, a.written_off_at
  FROM assets a
 WHERE a.asset_code LIKE 'COM01%'
   AND a.status <> 'active'
   AND COALESCE(a.is_active, true) = true
   AND COALESCE(a.serial_no, '') <> '';

GRANT SELECT ON survey_written_off_v TO survey_app;

-- ตรวจผล: จำนวนเครื่อง T ที่มี Serial และเคส Y92JY3 / Y8PRDT
SELECT COUNT(*) AS pos_written_off FROM survey_written_off_v;
SELECT asset_code, seq, asset_name, serial_no, store_code FROM survey_written_off_v WHERE serial_norm IN ('Y92JY3', 'Y8PRDT');
