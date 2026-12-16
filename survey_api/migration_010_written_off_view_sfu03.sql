-- migration_010: ให้ view ตัดจำหน่ายครอบคลุมกลุ่ม SFU03 (Cash Drawer / Scanner POS รุ่นเก่า) นอกเหนือจาก COM01
-- เดิม view กรองเฉพาะ asset_code LIKE 'COM01%' จึงไม่เห็นแถว SFU03 ที่เพิ่มจาก import_sfu03_writeoff.sql
-- รันก่อน/หลัง import_sfu03_writeoff.sql ก็ได้ แล้วกด "จับคู่ใหม่ทั้งรอบ" ใน Dashboard
CREATE OR REPLACE VIEW survey_written_off_v AS
SELECT a.id AS asset_id, a.asset_code, a.seq, a.name AS asset_name, a.serial_no,
       survey_norm(a.serial_no) AS serial_norm, a.location_code, survey_store_of(a.location_code) AS store_code,
       (SELECT m.asset_type FROM survey_register_map m WHERE m.is_active AND a.name ~* m.pattern ORDER BY m.id LIMIT 1) AS asset_type,
       a.purchase_date, a.status, a.write_off_reason, a.write_off_remark, a.written_off_at
  FROM assets a
 WHERE (a.asset_code LIKE 'COM01%' OR a.asset_code LIKE 'SFU03%')
   AND a.status <> 'active'
   AND COALESCE(a.is_active, true) = true
   AND COALESCE(a.serial_no, '') <> '';

GRANT SELECT ON survey_written_off_v TO survey_app;

-- ตรวจผล: จำนวนแถว SFU03 ที่ view เห็น (ควรได้ 64 หลังรัน import_sfu03_writeoff.sql)
SELECT COUNT(*) AS sfu03_seen FROM survey_written_off_v WHERE asset_code LIKE 'SFU03%';
