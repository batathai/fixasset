-- migration_007: รายละเอียดผลจับคู่ (เหตุผล/คู่ใกล้เคียง) + ตารางเก็บคู่ที่ HQ ยืนยัน (ให้ระบบเรียนรู้)
-- รันใน Neon ก่อน push backend (ถ้ายังไม่รัน ระบบยังจับคู่ได้เหมือนเดิม แต่ไม่เก็บเหตุผลและกดยืนยันไม่ได้)
ALTER TABLE survey_submissions ADD COLUMN IF NOT EXISTS match_detail jsonb;

CREATE TABLE IF NOT EXISTS survey_serial_confirmations (
  id           serial PRIMARY KEY,
  serial_norm  text    NOT NULL,           -- Serial (หลัง survey_norm) ที่สาขาพิมพ์มา
  asset_id     integer NOT NULL,           -- เครื่องใน assets ที่ HQ ยืนยันว่าเป็นเครื่องเดียวกัน
  confirmed_by text,
  created_at   timestamptz DEFAULT now(),
  UNIQUE (serial_norm, asset_id)
);

GRANT SELECT, INSERT ON survey_serial_confirmations TO survey_app;
GRANT USAGE ON SEQUENCE survey_serial_confirmations_id_seq TO survey_app;

-- ตรวจผล (ควรได้ 1 แถว column_name = match_detail และตาราง survey_serial_confirmations)
SELECT column_name FROM information_schema.columns WHERE table_name = 'survey_submissions' AND column_name = 'match_detail';
SELECT table_name FROM information_schema.tables WHERE table_name = 'survey_serial_confirmations';
