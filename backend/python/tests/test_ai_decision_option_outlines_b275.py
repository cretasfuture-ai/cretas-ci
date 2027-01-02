"""B275-ZH-INTENT-R2-1202: 选项说明补充 (decision._ORDER_OPTION_DESCRIPTIONS) 的契约测试。

只测说明本身的形状和接线: 意图码在目录里、读写口径和目录一致、两个提示词入口 (Choice 选项 / 粗选目录行)
都带上了说明、说明不被 80 字截断吃掉。⛔ 不测也不加任何句式规则。
"""
import json
from pathlib import Path
from unittest.mock import AsyncMock

import pytest

from ai.matcher import decision

B275_CODES = ["EFFICIENCY_COMPARISON", "REPORT_EFFICIENCY", "SHIPMENT_CREATE", "SHIPMENT_CONFIRM_CREATE",
              "MATERIAL_BATCH_QUERY", "REPORT_FINISHED_GOODS_STOCK"]
WRITE_CODES = {"SHIPMENT_CREATE", "SHIPMENT_CONFIRM_CREATE"}
CATALOG = json.loads((Path(decision.__file__).resolve().parents[1] / "data" / "factory-intent-catalog.json")
                     .read_text(encoding="utf-8"))
BY_CODE = {r["intent_code"]: r for r in CATALOG["canonical_intents"]}


@pytest.mark.parametrize(("question", "code", "scope"), [
    ("本月原料入库重量", "INVENTORY_INBOUND_PERIOD_SUMMARY", "原料入库重量"),
    ("本月成品入库总重量", "INVENTORY_INBOUND_PERIOD_SUMMARY", "成品入库总重量"),
    ("本月原料入库批次列表", "MATERIAL_BATCH_QUERY", "原料入库批次列表"),
    ("牛腩还剩多少", "MATERIAL_BATCH_QUERY", "还剩多少"),
    ("抄码品称重汇总", "ABACA_WEIGHT_SUMMARY", "逐箱称重"),
    ("成品入库单确认了吗", "WAREHOUSE_FINISHED_GOODS_RECEIPT_STATUS", "入库确认进度"),
])
def test_b291_competing_options_keep_distinct_scopes_in_short_and_full_prompts(question, code, scope):
    from ai.factory_catalog import project_reclassified_row

    codes = ["INVENTORY_INBOUND_PERIOD_SUMMARY", "MATERIAL_BATCH_QUERY", "ABACA_WEIGHT_SUMMARY",
             "WAREHOUSE_FINISHED_GOODS_RECEIPT_STATUS"]
    rows = [project_reclassified_row(dict(BY_CODE[c], description="旧描述")) for c in codes[:3]]
    rows.append(BY_CODE[codes[-1]])
    for texts in ([row["description"] for row in rows], decision._local_labels(rows),
                  [decision._catalog_line(row) for row in rows],
                  [decision.intent_text(row)[:60] for row in rows]):
        assert [c for c, text in zip(codes, texts) if scope in text] == [code]
    prompt = decision.build_choice_messages(question, "factory_super_admin", rows)[1]["content"]
    assert question in prompt and f"{code}：{decision.intent_text(rows[codes.index(code)])[:60]}" in prompt


@pytest.mark.parametrize("code", B275_CODES)
def test_outline_targets_a_live_catalog_intent(code):
    assert code in BY_CODE and BY_CODE[code].get("is_active", True) is True
    assert code in decision._ORDER_OPTION_DESCRIPTIONS


@pytest.mark.parametrize("code", B275_CODES)
def test_outline_reaches_both_prompt_entrances_untruncated(code):
    row = BY_CODE[code]
    outline = decision._ORDER_OPTION_DESCRIPTIONS[code]
    assert outline in decision.intent_text(row)      # Choice 选项文本
    assert outline in decision._catalog_line(row)    # 粗选 / 合并理解目录行
    # 说明排在原描述 (被截到 80 字) 之前, 不会因为原描述很长而丢失
    assert decision.intent_text(row).split("：", 1)[1].startswith(outline)


# 每个意图必须原样出现在选项文本前 60 字里的边界句。
# 守的是两个 [:60] 截断入口: decision.build_choice_messages 和 fallback_combo._state_text
# (都是 intent_text(r)[:60], 含「名称：」前缀); 边界排在后半句就会被截掉。
BOUNDARY = {
    "EFFICIENCY_COMPARISON": "单时段效率用效率报表",
    "REPORT_EFFICIENCY": "跨时期对比用效率对比",
    "SHIPMENT_CREATE": "按订单确认发货用确认发货",
    "SHIPMENT_CONFIRM_CREATE": "说确认发货、按订单发货时选它",
    "MATERIAL_BATCH_QUERY": "能定位就直接查询即可",
    "REPORT_FINISHED_GOODS_STOCK": "不支持按指定品名筛选",
}


@pytest.mark.parametrize("code", B275_CODES)
def test_boundary_survives_the_60_char_truncation_of_both_entrances(code):
    row = BY_CODE[code]
    boundary = BOUNDARY[code]
    assert boundary in decision._ORDER_OPTION_DESCRIPTIONS[code]
    assert boundary in decision.intent_text(row)[:60]
    # 两个入口真实构造的文本, 不只是 intent_text 本身
    msgs = decision.build_choice_messages("随便", "factory_super_admin", [row])
    assert boundary in msgs[1]["content"]
    from ai.matcher import fallback_combo
    assert boundary in fallback_combo._state_text("随便", "factory_super_admin", None, [row])


WRITE_ACTION_WORDS = ("新建", "建发货单", "确认发货")
READ_LEADING_WORDS = ("查询", "列出", "查看", "统计", "汇总")


@pytest.mark.parametrize("code", sorted(WRITE_CODES))
def test_write_intent_outline_is_an_action_not_a_lookup(code):
    outline = decision._ORDER_OPTION_DESCRIPTIONS[code]
    assert any(w in outline for w in WRITE_ACTION_WORDS)
    assert not outline.startswith(READ_LEADING_WORDS)
    assert "发货单列表" not in outline and "查询发货" not in outline


@pytest.mark.parametrize("code", sorted(set(B275_CODES) - WRITE_CODES))
def test_read_intent_outline_never_asks_to_create_or_execute(code):
    outline = decision._ORDER_OPTION_DESCRIPTIONS[code]
    assert not any(w in outline for w in ("创建", "新建", "建发货单", "审批", "执行", "确认发货"))


def test_confusable_pairs_point_at_each_other():
    d = decision._ORDER_OPTION_DESCRIPTIONS
    expiry = decision._CHOICE_OPTION_DESCRIPTIONS["MATERIAL_EXPIRING_ALERT"]
    assert "保质期" in expiry and "低库存预警" in expiry
    overview = decision._CHOICE_OPTION_DESCRIPTIONS["REPORT_INVENTORY"]
    assert "库存总价值" in overview and "批次明细" in overview
    assert "按品名" in d["MATERIAL_BATCH_QUERY"] and "包装材料" in d["MATERIAL_BATCH_QUERY"]
    assert "确认发货" in d["SHIPMENT_CREATE"] and "订单" in d["SHIPMENT_CONFIRM_CREATE"]
    assert "对比" in d["EFFICIENCY_COMPARISON"] and "对比" in d["REPORT_EFFICIENCY"]


@pytest.mark.parametrize("question,expected,siblings,boundaries", [
    ("本月原料入库重量", "INVENTORY_INBOUND_PERIOD_SUMMARY",
     ["REPORT_PRODUCTION", "MATERIAL_TODAY_RECEIVING_QUERY"],
     ("原料入库重量默认合计", "无需品名或批号")),
    ("查一下11月批次", "PRODUCTION_BATCH_COUNT_QUERY",
     ["MATERIAL_BATCH_WIP_QUERY", "INVENTORY_INBOUND_PERIOD_SUMMARY"], ("月份或期间查批次", "默认按创建日期")),
    ("查一下11月，批次", "PRODUCTION_BATCH_COUNT_QUERY",
     ["TRACE_BATCH", "TRACE_FULL"], ("月份或期间查批次", "默认按创建日期")),
    ("上个月的毛利率是多少", "REPORT_SALES_MARGIN_SUMMARY",
     ["INCOME_STATEMENT_QUERY", "SKU_GROSS_MARGIN"],
     ("期间毛利率", "默认按全厂发货汇总")),
])
def test_period_defaults_are_visible_only_on_the_matching_choice(question, expected, siblings, boundaries):
    from ai.factory_catalog import project_reclassified_row
    from ai.matcher import fallback_combo, qwen4_unified

    row = project_reclassified_row(dict(BY_CODE[expected], description="旧描述"))
    rows = [BY_CODE[c] for c in siblings] + [row]
    prompt = fallback_combo._state_text(question, "factory_super_admin", None, rows)
    assert question in prompt
    views = [decision._local_labels(rows),
             qwen4_unified.format_candidate_table(rows).splitlines(),
             [next(line for line in prompt.splitlines() if line.startswith(r["intent_code"] + "："))
              for r in rows]]
    # REPORT_SALES_MARGIN_SUMMARY's raw catalog description is locked to the SQL migration text
    # (tests/test_profit_tool_group_contract.py); its concise scope lives in decision.py overrides.
    if expected != "REPORT_SALES_MARGIN_SUMMARY":
        views.insert(0, [r["description"] for r in rows])
    for texts in views:
        for boundary in boundaries:
            assert [r["intent_code"] for r, text in zip(rows, texts) if boundary in text] == [expected]
            assert boundary in decision._short_scope(row)


@pytest.mark.asyncio
@pytest.mark.parametrize("question,expected,siblings,boundaries", [
    ("本月原料入库重量", "INVENTORY_INBOUND_PERIOD_SUMMARY",
     {"MATERIAL_BATCH_QUERY": "不合计"}, ("原料入库重量", "默认合计")),
    ("帮我看下最近7天采购单，别太多，先看前20条", "PURCHASE_ORDER_LIST",
     {"ORDER_LIST": "销售订单", "PURCHASE_FINANCE_APPROVE": "财务审核",
      "PROCUREMENT_ORDER_CREATE": "新建", "PURCHASE_ORDER_APPROVE": "审批"},
     ("已有采购单", "前几条")),
    ("How is our factory performing this month?", "REPORT_DASHBOARD_OVERVIEW",
     {"MONTHLY_FINANCIAL_CLOSE": "财务三表"}, ("全厂经营概况", "整体表现")),
    ("Come sta andando la fabbrica questo mese?", "REPORT_DASHBOARD_OVERVIEW",
     {"MONTHLY_FINANCIAL_CLOSE": "财务三表"}, ("全厂经营概况", "整体表现")),
])
async def test_reviewed_scopes_survive_shortlist_and_choice_limits(monkeypatch, question, expected, siblings, boundaries):
    from ai.factory_catalog import project_reclassified_row
    from ai.matcher import fallback_combo, qwen4_unified
    from common import llm_router, stage_decision

    codes = [*siblings, expected]
    rows = [project_reclassified_row(dict(BY_CODE[code], description="旧描述", keywords=["过期关键词"]))
            for code in codes]
    monkeypatch.setattr(stage_decision, "requested", lambda: False)
    monkeypatch.setattr(llm_router, "local_decision_logprobs", lambda: True)
    matcher = decision.DecisionMatcher()
    matcher._shortlist_native = AsyncMock(return_value=None)
    matcher._call = AsyncMock(return_value={"choices": [{"message": {"content": '{"candidates":[1]}'}}]})
    await matcher.shortlist(question, "factory_super_admin", rows)
    prompt = matcher._call.await_args.args[0]["messages"]
    assert question in prompt[1]["content"]
    compact = prompt[0]["content"].splitlines()
    fallback = fallback_combo._state_text(question, "factory_super_admin", None, rows)
    for texts in (
        [next(line for line in compact if line.startswith(f"{sorted(codes).index(c) + 1} ")) for c in codes],
        [row["description"] for row in rows],
        [decision._catalog_line(row) for row in rows],
        decision._local_labels(rows),
        [decision.intent_text(row)[:60] for row in rows],
        qwen4_unified.format_candidate_table(rows).splitlines(),
        [next(line for line in fallback.splitlines() if line.startswith(c + "：")) for c in codes],
    ):
        options = dict(zip(codes, texts))
        assert all("旧描述" not in text and "过期关键词" not in text for text in texts)
        for boundary in boundaries:
            assert [code for code, text in options.items() if boundary in text] == [expected]
        for sibling, boundary in siblings.items():
            assert boundary in options[sibling]
    if expected == "REPORT_DASHBOARD_OVERVIEW":
        for label in (decision._local_labels(rows)[-1], decision.intent_text(rows[-1])[:60]):
            assert "Factory performance" in label and "andamento" in label


def test_custom_overview_preserves_its_own_description_and_keywords():
    row = dict(BY_CODE["REPORT_DASHBOARD_OVERVIEW"], factory_id="F006",
               description="本厂专用面板", keywords=["自定义指标"])
    for text in (decision.intent_text(row), decision._catalog_line(row)):
        assert "本厂专用面板" in text and "自定义指标" in text and "Factory performance" not in text


def test_existing_order_outlines_unchanged():
    assert decision._ORDER_OPTION_DESCRIPTIONS["ORDER_LIST"] == "列出或计数销售订单，可限定下单日期区间或筛选状态。"
