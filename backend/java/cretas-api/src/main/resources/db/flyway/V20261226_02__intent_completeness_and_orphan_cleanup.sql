-- P2.4: Deactivate 14 legacy/hardware orphan intents lacking resolver capability,
-- and add 4 read-only intents covering newly synced Blacklake auxiliary datasets.
-- PostgreSQL 13 compatible and idempotent.

-- 1. Temporarily deactivate confirmed orphan intents (only when tool_name & handler_class are empty).
UPDATE ai_intent_configs
SET is_active = FALSE,
    updated_at = NOW()
WHERE intent_code IN (
    'CAMERA_EVENTS',
    'CAMERA_STATUS',
    'SCALE_LIST_PROTOCOLS',
    'SCALE_PROTOCOL_DETECT',
    'SCALE_WEIGHT_QUERY',
    'COLD_CHAIN_MONITORING',
    'COLD_CHAIN_TEMPERATURE',
    'FOOD_SAFETY_RECALL',
    'FOOD_SAMPLE_LIFECYCLE',
    'SSOP_DAILY_SANITATION',
    'ORDER_FILTER',
    'PRODUCTION_PLAN_CREATE_FULL',
    'QUERY',
    'SYSTEM_NOTIFICATION'
)
  AND (tool_name IS NULL OR tool_name = '')
  AND (handler_class IS NULL OR handler_class = '')
  AND is_active = TRUE;

-- 2. Add 4 read-only intents for Blacklake auxiliary datasets.
INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'OUTSOURCE_TASK_QUERY', '委外加工任务与收发查询', 'PRODUCTION', 'LOW',
    1, '["委外","外协","委外加工","委外发料","委外收货","委外退料"]'::jsonb, NULL, 'production:read', '[]',
    86, '查询委外加工任务进度、发料/收货/退料情况（只读），支持按委外商、产品或工序筛选。', 'outsource_task_query',
    'PRODUCTION', 'QUERY', 'OUTSOURCE_TASK', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;

INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'PURCHASE_REQUIREMENT_QUERY', '采购需求与待下单缺料查询', 'PROCUREMENT', 'LOW',
    1, '["采购需求","缺料需求","待下单缺料","备料缺口","物料需求"]'::jsonb, NULL, 'procurement:read', '[]',
    86, '查询采购需求单与待补缺料明细（只读），区别于已下单的采购订单列表。', 'shortage_analyze',
    'PROCUREMENT', 'QUERY', 'PURCHASE_REQUIREMENT', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;

INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'CUSTOMER_RECEIPT_QUERY', '收款单与应收单据查询', 'FINANCE', 'LOW',
    1, '["收款单","回款记录","实收款","应收单","逾期应收单"]'::jsonb, NULL, 'finance:read', '[]',
    87, '查询客户收款单、回款记录与逾期应收单据（只读，需财务查看权限）。', 'accounts_receivable_aging',
    'FINANCE', 'QUERY', 'AR_DOCUMENT', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;

INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    gen_random_uuid()::text, NULL, 'PARTNER_PRICE_QUERY', '客户与供应商协议价查询', 'FINANCE', 'MEDIUM',
    1, '["协议价","客户价格","供应商报价","合同价","合作价","历史成交价"]'::jsonb, NULL, 'finance:read', '[]',
    85, '查询客户或供应商协议价格及最近成交价（只读，敏感商业数据，需价格/财务查看权限）。', 'customer_price_memory_query',
    'FINANCE', 'QUERY', 'PARTNER_PRICE', 'FACTORY', TRUE, NOW(), NOW()
)
ON CONFLICT DO NOTHING;
