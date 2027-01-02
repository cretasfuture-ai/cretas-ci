"""Local decision adapters must retain candidate identity and both safe exits."""
import asyncio

import pytest

from ai.matcher import decision as d
from common import llm_router as router


ROWS = [
    {"intent_code": code, "intent_name": name, "description": "目录中的业务说明和适用范围" * 6}
    for code, name in [
        ("REPORT_INVENTORY", "库存汇总报表"),
        ("REPORT_FINISHED_GOODS_STOCK", "成品库存"),
        ("MATERIAL_BATCH_QUERY", "原料批次查询"),
        ("SKU_GROSS_MARGIN", "商品毛利"),
        ("REPORT_SALES_MARGIN_SUMMARY", "销售毛利"),
    ]
]


@pytest.mark.parametrize("layout", ["1", "options_first"])
@pytest.mark.parametrize("native", [True, False])
@pytest.mark.parametrize("choice", ["REPORT_FINISHED_GOODS_STOCK", "NONE", "CLARIFY"])
def test_local_protocols_keep_roles_history_and_codes(monkeypatch, native, choice, layout):
    monkeypatch.setenv("AI_LOCAL_COMPACT_CHOICE", layout)
    monkeypatch.setattr(router, "decision_cloud_enabled", lambda: False)
    monkeypatch.setattr(router, "local_decision_logprobs", lambda: native)
    m = d.DecisionMatcher()
    question = "那昨天呢？"
    history = [{"role": "user", "content": "查一下可发的数量"}]
    opts, _ = m._choice_setup(question, ROWS, True)
    labels = d._local_labels(opts)
    letter = d.LETTERS[[r["intent_code"] for r in opts].index(choice)]

    def check_state(text):
        assert question in text and history[0]["content"] in text and d.role_line("operator") in text

    async def logprobs(payload, **kwargs):
        assert native and payload["max_tokens"] == 1 and payload["logprobs"]
        system, user = payload["messages"]
        assert system["content"] == d.STRICT_SYSTEM
        check_state(user["content"])
        is_first = user["content"].index(question) < user["content"].index("A. ")
        assert is_first == (layout == "1")
        for key, label in zip(d.LETTERS, labels):
            assert f"{key}. {label}" in user["content"]
        body = {"choices": [{"logprobs": {"content": [{"top_logprobs": [{"token": letter, "logprob": 0}]}]}}]}
        assert kwargs["body_validator"](body) is None
        return body

    async def typed(state, choices, **kwargs):
        assert not native and kwargs["name"] == "intent"
        check_state(state)
        assert "可能相关的功能" not in state
        assert "总和必须为1" in state
        assert "明确不办" in state
        assert choices == list(zip(d.LETTERS, labels))
        return {key: float(key == letter) for key, _ in choices}

    monkeypatch.setattr(m, "_call", logprobs)
    monkeypatch.setattr(router, "local_choice", typed)
    result = asyncio.run(m.choose_qwen(question, "operator", ROWS, history, special_options=True))
    assert result[d._SPECIAL_KEYS.get(choice, choice)] == 1
    assert set(result) == {r["intent_code"] for r in ROWS} | {d.NONE_KEY, d.CLARIFY_KEY}


@pytest.mark.parametrize("cloud,flag", [(False, "0"), (False, None), (False, "unknown"), (True, "1"), (True, "options_first")])
def test_disabled_and_cloud_leave_old_prompt_intact(monkeypatch, cloud, flag):
    if flag is None:
        monkeypatch.delenv("AI_LOCAL_COMPACT_CHOICE", raising=False)
    else:
        monkeypatch.setenv("AI_LOCAL_COMPACT_CHOICE", flag)
    monkeypatch.setattr(router, "decision_cloud_enabled", lambda: cloud)
    monkeypatch.setattr(router, "local_decision_logprobs", lambda: True)
    m = d.DecisionMatcher()
    opts, _ = m._choice_setup("查询", ROWS, False)
    expected = d.build_choice_messages("查询", None, opts)

    async def capture(payload, **kwargs):
        assert payload["messages"] == (expected if cloud else expected[:-1])
        return {}

    monkeypatch.setattr(m, "_call", capture)
    assert not any(asyncio.run(m.choose_qwen("查询", None, ROWS)).values())


def test_distinct_codes_and_compact_labels():
    rows = [{"intent_name": "同名", "intent_code": code} for code in ("LEFT", "RIGHT")]
    assert d._local_labels(rows) == ["LEFT：同名", "RIGHT：同名"]
    labels = d._local_labels(ROWS + d.SPECIAL_OPTIONS)
    assert len(set(labels)) == len(ROWS) + 2
    assert "库龄" in labels[0] and "可用" in labels[1] and "原辅料" in labels[2]
    assert "商品" in labels[3] and "渠道" in labels[4]
    batch, full, stats, quality = d._local_labels([
        {"intent_code": code} for code in
        ("TRACE_BATCH", "BATCH_FULL_TRACE", "QUALITY_STATS", "QUALITY_CHECK_SUMMARY")
    ])
    assert "数量" in batch and "受影响客户" in full
    assert "期间" in stats and "必须指定批次号" in quality
    assert sum(map(len, labels)) < sum(len(d.intent_text(r)[:60]) for r in ROWS + d.SPECIAL_OPTIONS)


def test_local_labels_capture_tool_direction_and_suggested_replenishment():
    stock, buy, forward, reverse = d._local_labels([
        {"intent_code": code} for code in
        ("MATERIAL_LOW_STOCK_ALERT", "STOCK_ALERT", "LINEAGE_QUERY", "BATCH_TRACE_BY_CUSTOMER")
    ])
    assert "安全库存" in stock and "建议补货数量" not in stock
    assert "实际余量" in stock and "不提供补货建议或概念解释" in stock
    assert "建议补货数量" in buy
    assert "原料批次" in forward and "下游生产批次" in forward
    assert "反查生产批次" in reverse
    chart, full = d._local_labels([
        {"intent_code": "FINANCIAL_CHART_GENERATE"}, {"intent_code": "TRACE_FULL"}
    ])
    assert "毛利率趋势图" in chart and "出货客户" in full


def test_shipment_counts_are_distinct_from_record_filters():
    detail, stats = d._local_labels([
        {"intent_code": "SHIPMENT_QUERY", "description": "按状态筛选出货记录"},
        {"intent_code": "SHIPMENT_STATS"},
    ])
    assert "按状态筛选" in detail and "各状态单数" not in detail
    assert "出货单总数" in stats and "各状态单数" in stats


def test_attendance_detail_and_monthly_totals_have_distinct_scopes():
    history, monthly = d._local_labels([
        {"intent_code": "ATTENDANCE_HISTORY"}, {"intent_code": "ATTENDANCE_MONTHLY"}
    ])
    assert "逐日" in history and "打卡时间" in history
    assert "历史日期或多日区间" in history
    assert "整月" in monthly and "缺勤天数" in monthly and "迟到早退次数" in monthly
    anomaly, = d._local_labels([{"intent_code": "ATTENDANCE_ANOMALY"}])
    assert "逐条" in anomaly and "漏打卡" in anomaly


def test_local_attendance_scope_distinguishes_groups_and_individuals():
    one, groups, overall, current, today = d._local_labels([
        {"intent_code": "ATTENDANCE_" + suffix}
        for suffix in ("DEPARTMENT", "STATS_BY_DEPT", "STATS", "STATUS", "TODAY")
    ])
    assert "一个部门" in one and "多个部门" in groups
    assert "总体指标" in overall and "此刻" in current
    assert "仅限今天" in today and "默认查本人" in today and "历史日期不适用" in today
    assert "到岗和离岗时间" in today


def test_local_inventory_labels_preserve_batch_filter_capability():
    finished, materials = d._local_labels(ROWS[1:3])
    assert "全厂" in finished and "不支持指定品名或批号" in finished
    assert "按批次号或品名" in materials and "原料入库批次列表" in materials
    assert "库存金额排名仅限全厂" in materials


def test_local_scopes_describe_actual_operations_with_empty_catalog_text():
    codes = [
        "FACTORY_MR_GENERATE", "FACTORY_MR_CLOSE", "PROCESS_TASK_ANALYSIS",
        "PROCESS_TASK_SUMMARY", "REUSABLE_CONTAINER_RETURN_IN", "REUSABLE_CONTAINER_SHIP_OUT",
        "SSOP_EXECUTION_TODAY", "SSOP_EXECUTE_COMPLETE", "WORKFLOW_RULE_TEST",
    ]
    labels = d._local_labels([{"intent_code": code, "description": ""} for code in codes])
    for label, term in zip(labels, ("生成", "关闭", "延期", "报工", "归还", "出库", "列出", "签名", "模拟"), strict=True):
        assert term in label


def test_local_approval_and_invoice_scopes_do_not_offer_retired_writes():
    order, tax, review, finance, transfer = d._local_labels([
        {"intent_code": code} for code in (
            "FINANCE_INVOICE_REQUEST", "TAX_GROUP_INVOICE", "FINANCE_INVOICE_APPROVE",
            "PURCHASE_FINANCE_APPROVE", "TRANSFER_APPROVE",
        )
    ])
    assert "手工申请已停用" in order and "只读" in tax
    assert "审核通过" in review and "仅指引" in finance and "OA" in transfer


def test_short_preview_preserves_unique_codes_and_safe_exits():
    rows = [{"intent_code": k, "intent_name": "同名", "description": "长" * 55 + k}
            for k in ("LEFT", "RIGHT")]
    left, right, none, clarify = d._local_labels(rows + d.SPECIAL_OPTIONS)
    assert left.startswith("LEFT：") and right.startswith("RIGHT：")
    assert [none, clarify] == [d.intent_text(r)[:60] for r in d.SPECIAL_OPTIONS]


def test_local_json_without_exits_only_mentions_available_choices(monkeypatch):
    monkeypatch.setenv("AI_LOCAL_COMPACT_CHOICE", "1")
    monkeypatch.setattr(router, "decision_cloud_enabled", lambda: False)
    monkeypatch.setattr(router, "local_decision_logprobs", lambda: False)

    async def capture(state, choices, **kwargs):
        assert "明确不办" not in state
        assert "总和必须为1" in state and len(choices) == len(ROWS)
        return {"A": 1}

    monkeypatch.setattr(router, "local_choice", capture)
    result = asyncio.run(d.DecisionMatcher().choose_qwen("库存", "viewer", ROWS, [], False))
    assert set(result) == {r["intent_code"] for r in ROWS}
