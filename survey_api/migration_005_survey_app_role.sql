-- 005: DB role แยกสำหรับ backend ของ Survey (สิทธิ์น้อยที่สุด)
-- รันใน Neon SQL editor ด้วยบัญชีเจ้าของฐาน (neondb_owner)
-- ⚠️ แก้ 'ตั้งรหัสผ่านที่นี่' เป็นรหัสผ่านที่สร้างเอง (ยาว สุ่ม) ก่อนรัน
--    ห้ามเก็บรหัสผ่านนี้ลงไฟล์/โค้ด/แชท — ใส่เฉพาะใน DATABASE_URL ของ Railway
-- ทำได้แค่: อ่าน survey_register_v (view ที่อ่าน assets), อ่าน/เขียนตาราง survey_* ที่ backend ใช้
-- ทำไม่ได้: แก้/ลบ assets หรือตารางของ Fix Asset, DELETE ข้อมูล Survey

BEGIN;

CREATE ROLE survey_app LOGIN PASSWORD 'ตั้งรหัสผ่านที่นี่';

GRANT USAGE ON SCHEMA public TO survey_app;

-- อ่านทะเบียนผ่าน view เท่านั้น (view ทำงานด้วยสิทธิ์เจ้าของ จึงไม่ต้องให้สิทธิ์บน assets)
GRANT SELECT ON survey_register_v TO survey_app;

-- ตารางที่ backend อ่าน/เขียน
GRANT SELECT, INSERT, UPDATE ON survey_submissions TO survey_app;
GRANT SELECT, INSERT, UPDATE ON survey_rounds      TO survey_app;
GRANT SELECT                 ON survey_stores      TO survey_app;
GRANT INSERT                 ON survey_audit_log   TO survey_app;

-- sequence ของ id ที่ใช้ตอน INSERT
GRANT USAGE ON SEQUENCE survey_submissions_id_seq TO survey_app;
GRANT USAGE ON SEQUENCE survey_rounds_id_seq      TO survey_app;
GRANT USAGE ON SEQUENCE survey_audit_log_id_seq   TO survey_app;

GRANT EXECUTE ON FUNCTION survey_norm(text) TO survey_app;

-- ตรวจผล: ควรเห็น 5 ตาราง/view ตามสิทธิ์ข้างบน และไม่มี assets
SELECT table_name, string_agg(privilege_type, ', ' ORDER BY privilege_type) AS privileges
FROM information_schema.role_table_grants
WHERE grantee = 'survey_app'
GROUP BY table_name ORDER BY table_name;

COMMIT;
