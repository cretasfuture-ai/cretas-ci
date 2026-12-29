-- The PostgreSQL catalog lacks the read tool that was seeded in the legacy MySQL schema.
-- Keep tenant overrides and deliberately disabled registrations intact.
INSERT INTO ai_intent_configs (
    id, factory_id, intent_code, intent_name, intent_category, sensitivity_level,
    quota_cost, keywords, required_roles, required_permission, required_entities,
    priority, description, tool_name, semantic_domain, semantic_action,
    semantic_object, business_type, is_active, created_at, updated_at
)
VALUES (
    -- NULL factory_id can repeat under the composite key. Reuse any existing
    -- global ID so the primary key also protects disabled or soft-deleted rows.
    COALESCE((SELECT id FROM ai_intent_configs
              WHERE factory_id IS NULL AND intent_code = 'EQUIPMENT_LIST' LIMIT 1),
             'afab5496-3d7c-45fa-989a-e74189ba82bb'),
    NULL, 'EQUIPMENT_LIST', '设备台账', 'EQUIPMENT', 'LOW',
    1, '[]'::jsonb, NULL, 'equipment:read', '[]',
    85, '分页查询工厂设备清单，包括正常运行的设备，列出名称、编号、类型和状态。',
    'equipment_list', 'EQUIPMENT', 'QUERY', 'EQUIPMENT', 'FACTORY', TRUE, NOW(), NOW()
)
-- Only a repeat of the global row is harmless. A tenant-only registration
-- under a unique intent_code must fail visibly instead of pretending to install.
ON CONFLICT (id) DO NOTHING;
