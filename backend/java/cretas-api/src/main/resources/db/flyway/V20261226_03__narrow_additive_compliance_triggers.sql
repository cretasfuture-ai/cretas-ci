-- V20261225_03__narrow_additive_compliance_triggers.sql
--
-- B643: Narrow ADDITIVE_* platform intent descriptions and keyword triggers so
-- enterprise batch/BOM/recipe compliance tools do not intercept general national
-- standard (GB 2760), regulation clause, or abstract additive usage questions
-- (which belong to NONE / food safety KB QA).
--
-- Idempotent UPDATE on platform rows only (factory_id IS NULL AND deleted_at IS NULL).
-- Tenant overrides and permissions are untouched.

UPDATE ai_intent_configs
SET
    description = CASE intent_code
        WHEN 'ADDITIVE_COMPLIANCE' THEN
            '工厂批次/BOM/配方添加剂合规校验 (企业数据 Skill, food-additive-compliance). 仅用于核验指定批次 (batchNumber) 或具体配方的实际投料用量是否超限并生成营养标签草稿. 不适用于一般国家标准条文、法规条款或抽象添加剂使用规定问答 (应走 NONE / 食品知识库问答). read-only.'
        WHEN 'ADDITIVE_CHECK' THEN
            '工厂批次添加剂限量校验 (企业数据工具). 仅用于核验指定批次 (batchNumber) 或具体配方实际投料用量 (ingredients) 跟 max_limit 比较并标记超限. 不适用于一般国家标准条文、法规条款或抽象添加剂使用规定问答 (应走 NONE / 食品知识库问答). read-only.'
        WHEN 'ADDITIVE_COMPLIANCE_QUALITY' THEN
            '质量主管放行前指定批次添加剂合规判定 (企业数据工具). 仅用于核验特定批次 (batchNumber) 及其 BOM 实际投料用量 (ingredients), 输出 compliant + 超限项 + releaseHint. 无 ingredients 时引导去 BOM 页面. 不适用于一般国家标准条文、法规条款或抽象添加剂使用规定问答 (应走 NONE / 食品知识库问答).'
        WHEN 'ADDITIVE_BOM_COMPLIANCE' THEN
            '工厂 BOM/配方反查 + 添加剂综合合规校验 (企业数据工具). 仅用于检查本厂特定产品/BOM 配方 (productTypeId / bomRecipeId) 的实际配料用量: 查 BomRecipe → 遍历 items → fuzzy match GB 2760 → 算 perKgUsage → 0-80% green / 80-100% yellow / >100% red 综合 report. 不适用于一般国家标准条文、法规条款或抽象添加剂使用规定问答 (应走 NONE / 食品知识库问答). read-only.'
        WHEN 'ADDITIVE_SMART_MATCH' THEN
            '系统添加剂主数据智能匹配 (企业参考表工具). 仅用于将配方中的俗名/英文/化学名/INS 编码匹配到系统 additive_limits 表记录 (精确 code → 精确 name → aliases → name LIKE → Levenshtein top-3), 返回 foodCategories 聚合结果. 不适用于查询一般国家标准条文、法规条款、使用原则或禁止/限量规则问答 (应走 NONE / 食品知识库问答). read-only.'
    END,
    keywords = CASE intent_code
        WHEN 'ADDITIVE_COMPLIANCE' THEN
            '["批次添加剂合规","批次添加剂校验","这批添加剂超限了吗","X 批次添加剂超限了吗","BOM 添加剂合规","配方添加剂校验","GB 2760 批次校验","GB 2760 配方合规","营养标签草稿","合规标签草稿"]'::jsonb
        WHEN 'ADDITIVE_CHECK' THEN
            '["批次添加剂校验","GB 2760 批次校验","B- 添加剂超限了吗","这批添加剂用量","批次添加剂限量","实际投料添加剂校验"]'::jsonb
        WHEN 'ADDITIVE_COMPLIANCE_QUALITY' THEN
            '["B-X 添加剂合规吗","卤猪蹄批次添加剂超限了吗","放行前添加剂检查","放行前 GB 2760 判定","批次添加剂放行判定"]'::jsonb
        WHEN 'ADDITIVE_BOM_COMPLIANCE' THEN
            '["BOM 合规","配方添加剂校验","BOM 添加剂校验","配方添加剂超限","X 产品 BOM 合规","查 BOM 添加剂","BOM 检查添加剂","配方违法添加剂","P-X 配方合规","产品 BOM 添加剂"]'::jsonb
        WHEN 'ADDITIVE_SMART_MATCH' THEN
            '["添加剂编码匹配","INS 编码查询","系统里有没有这个添加剂","配方添加剂俗名匹配","配方添加剂英文名匹配","VC 系统能识别吗","Sodium Benzoate 系统匹配","MSG 编码查询"]'::jsonb
    END,
    updated_at = NOW()
WHERE factory_id IS NULL
  AND deleted_at IS NULL
  AND intent_code IN (
      'ADDITIVE_COMPLIANCE',
      'ADDITIVE_CHECK',
      'ADDITIVE_COMPLIANCE_QUALITY',
      'ADDITIVE_BOM_COMPLIANCE',
      'ADDITIVE_SMART_MATCH'
  );
