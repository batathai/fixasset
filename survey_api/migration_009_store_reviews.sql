-- migration_009: HQ กด "ตรวจสาขานี้เสร็จแล้ว" (ปิดผลสาขา) ต่อรอบ — ติ๊กเขียวในหน้า Store Survey
-- ถ้าสาขาส่งรายการใหม่หลังปิดผล (submitted_at > reviewed_at) หรือมีรายการ draft ระบบถือว่าปิดผลหมดอายุเอง
CREATE TABLE IF NOT EXISTS survey_store_reviews (
  round_id    integer     NOT NULL REFERENCES survey_rounds(id) ON DELETE CASCADE,
  store_code  text        NOT NULL,
  reviewed_by text,
  reviewed_at timestamptz NOT NULL DEFAULT now(),
  issues      integer     NOT NULL DEFAULT 0,
  note        text,
  PRIMARY KEY (round_id, store_code)
);
GRANT SELECT, INSERT, UPDATE, DELETE ON survey_store_reviews TO survey_app;

-- ตรวจผล (ควรได้ 4 แถว: SELECT/INSERT/UPDATE/DELETE)
SELECT privilege_type FROM information_schema.role_table_grants
WHERE grantee = 'survey_app' AND table_name = 'survey_store_reviews' ORDER BY 1;
