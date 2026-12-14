-- 004: ส่งงานได้ด้วยรูปอย่างเดียว (HQ พิมพ์ Serial ทีหลัง) + เก็บแหล่งที่มาของ Serial
BEGIN;
ALTER TABLE survey_submissions DROP CONSTRAINT survey_submissions_check;
ALTER TABLE survey_submissions ADD CONSTRAINT survey_submissions_check
  CHECK (status = 'draft' OR has_device = false
         OR serial_confirmed IS NOT NULL OR photo_url IS NOT NULL);
ALTER TABLE survey_submissions ADD COLUMN IF NOT EXISTS serial_source text
  CHECK (serial_source IN ('store','hq'));
COMMIT;
