-- migration_session_reopen_log.sql (2026-12-10)
-- บันทึกประวัติ "HQ เปิดรอบตรวจที่ปิดแล้วกลับมาสแกนต่อ" (ใครเปิด / เมื่อไหร่ / เพราะอะไร)
-- รันใน Neon SQL editor ก่อน deploy โค้ดที่เรียก PATCH /hq/sessions/{id}/reopen
CREATE TABLE IF NOT EXISTS session_reopen_logs (
    id           SERIAL PRIMARY KEY,
    session_id   INTEGER NOT NULL REFERENCES audit_sessions(id) ON DELETE CASCADE,
    branch_id    VARCHAR(20),
    reopened_by  TEXT,
    reason       TEXT NOT NULL,
    reopened_at  TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_session_reopen_logs_session ON session_reopen_logs(session_id);
