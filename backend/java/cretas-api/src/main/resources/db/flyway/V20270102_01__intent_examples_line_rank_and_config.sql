-- B411 R13 + B209-2: add colloquial examples for PRODUCTION_LINE_OUTPUT_RANK and FACTORY_CONFIG_AGENT.
-- NULL embeddings are backfilled by the Python vector backfill service; no existing rows modified.
INSERT INTO ai_intent_examples (intent_code, example_text, source) VALUES
  ('PRODUCTION_LINE_OUTPUT_RANK', '上周哪条线出得最多', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '哪条产线产量最高', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '本周各产线产出排名', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '按产线统计合格产出排行', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '哪条生产线产出最多', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '上个月哪条线产出最多', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '产线产出排行榜', 'MIGRATION_20270102'),
  ('PRODUCTION_LINE_OUTPUT_RANK', '各条产线产量谁排第一', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '缺料时不允许开工', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '开启缺料开工拦截', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '把工厂默认语言改成英语', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '把采购单价来源改成人工填写', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '把发货收入口径改成扣折扣和退货后的净额', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '开启工序超时拦截', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '把AI先问程度改成保守多问', 'MIGRATION_20270102'),
  ('FACTORY_CONFIG_AGENT', '修改本厂贸易口径配置', 'MIGRATION_20270102')
ON CONFLICT (intent_code, example_text) DO NOTHING;
