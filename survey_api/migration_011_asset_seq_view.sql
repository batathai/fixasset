-- migration_011: ให้หน้า HQ แสดงเลข SEQ ของ asset ที่จับคู่ (เช่น COM012021030003SEQ001)
-- view เล็กๆ อ่าน assets เฉพาะ id + seq ให้ survey_app (ไม่เปิดอ่านตาราง assets ตรงๆ)
-- ถ้ายังไม่รัน ระบบทำงานเหมือนเดิม แต่ไม่แสดง SEQ
CREATE OR REPLACE VIEW survey_asset_seq_v AS
SELECT a.id AS asset_id, a.seq
  FROM assets a;

GRANT SELECT ON survey_asset_seq_v TO survey_app;

-- ตรวจผล: ควรได้ตัวเลขเท่าจำนวน assets ทั้งหมด และเห็น seq เช่น 000, 001
SELECT COUNT(*) AS rows, COUNT(seq) AS with_seq FROM survey_asset_seq_v;
