-- B193: add team/department attendance headcount examples for ATTENDANCE_STATS_BY_DEPT.
-- NULL embeddings are backfilled by the Python vector backfill service; no existing rows modified.
INSERT INTO ai_intent_examples (intent_code, example_text, source) VALUES
  ('ATTENDANCE_STATS_BY_DEPT', '各班组今天的出勤人数', 'MIGRATION_20270103'),
  ('ATTENDANCE_STATS_BY_DEPT', '今天各班组出勤人数', 'MIGRATION_20270103'),
  ('ATTENDANCE_STATS_BY_DEPT', '今日各部门出勤人数', 'MIGRATION_20270103'),
  ('ATTENDANCE_STATS_BY_DEPT', '查看今天各个班组来了多少人', 'MIGRATION_20270103'),
  ('ATTENDANCE_STATS_BY_DEPT', '今天每个部门有多少人打卡', 'MIGRATION_20270103'),
  ('ATTENDANCE_STATS_BY_DEPT', '统计今天各班组到岗人数', 'MIGRATION_20270103')
ON CONFLICT (intent_code, example_text) DO NOTHING;
