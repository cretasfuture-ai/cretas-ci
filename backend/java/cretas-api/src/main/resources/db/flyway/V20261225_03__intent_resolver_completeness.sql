-- P2.3: Intent & resolver completeness (PostgreSQL 13 compatible, idempotent).
-- 1. Re-bind existing active orphan intents whose Java ToolExecutors already exist.
-- 2. Add 2 missing high-value read intents uncovered by Blacklake 41-resource & 24-query audit:
--    - ACCOUNTS_PAYABLE_QUERY -> accounts_payable_query
--    - PROCESS_COST_RANK_QUERY -> report_cost_query
-- Note: Legacy/hardware orphan intents (SCALE_*, CAMERA_*, QUERY, etc.) are intentionally untouched.

UPDATE ai_intent_configs
SET tool_name = 'report_cost_trend_analysis',
    updated_at = NOW()
WHERE intent_code = 'COST_TREND_ANALYSIS'
  AND (tool_name IS NULL OR tool_name = '');

UPDATE ai_intent_configs
SET tool_name = 'workreport_hours',
    updated_at = NOW()
WHERE intent_code = 'PRODUCTION_HOURS_REPORT'
  AND (tool_name IS NULL OR tool_name = '');

INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'ACCOUNTS_PAYABLE_QUERY', '应付供应商欠款查询', 'FINANCE', 'LOW',
    1, '["应付","欠供应商","待付款","供应商欠款","应付账款"]'::jsonb, NULL, 'finance:read', '[]',
    90, '查询应付供应商欠款汇总与待付款排名（只读），支持按供应商名称筛选。', 'accounts_payable_query',
    'FINANCE', 'QUERY', 'ACCOUNTS_PAYABLE', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;

INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'PROCESS_COST_RANK_QUERY', '各工序人工与加工成本排行', 'REPORT', 'LOW',
    1, '["工序成本","人工成本","加工成本","工序排行","哪道工序成本高"]'::jsonb, NULL, 'finance:read,production:read', '[]',
    88, '查询各工序人工与加工成本金额、工时与排行（只读，不含制造费用）。', 'report_cost_query',
    'COST', 'QUERY', 'PROCESS_COST', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;
