-- migration_006: ให้ survey_app ลบรอบสำรวจที่ว่างได้ (ปุ่ม "ลบรอบ" ในหน้า HQ)
-- ใช้เฉพาะจาก endpoint DELETE /hq/rounds/{id} (editor) ที่ตรวจเงื่อนไขในโค้ดก่อนลบทุกครั้ง
GRANT DELETE ON survey_rounds TO survey_app;
GRANT DELETE ON survey_submissions TO survey_app;

-- ตรวจผล (ควรเห็น DELETE ทั้งสองตาราง)
SELECT table_name, privilege_type
FROM information_schema.role_table_grants
WHERE grantee = 'survey_app' AND privilege_type = 'DELETE'
ORDER BY table_name;
