"""B413: inspect the actual model inputs without calling a provider."""
import json
from pathlib import Path

import pytest

from ai.matcher import decision, fallback_combo


def test_latest_approved_purchase_is_visible_in_price_history_options():
    from ai.factory_catalog import get_catalog

    row = get_catalog()["canonical"]["PRICE_HISTORY_QUERY"]
    question = "白砂糖上次采购的单价是多少？"
    role = "procurement_manager"
    shortlist = decision.build_shortlist_messages(question, role, [row])
    choice = decision.build_choice_messages(question, role, [row])
    _, options = fallback_combo.build_aliyun_intent_prompt(
        decision.DecisionMatcher(), question, role, [row], None
    )
    for text in ("\n".join(msg["content"] for msg in shortlist),
                 choice[1]["content"], dict(options)["PRICE_HISTORY_QUERY"]):
        assert "最近一次已审批采购" in text and "未税单价" in text
        assert "环比" in text and "同比" not in text


@pytest.mark.parametrize("role", ["procurement_manager", "viewer"])
@pytest.mark.parametrize("question", ["2026年11月采购订单有多少单", "2026年12月采购金额是多少",
                                      "帮我看下最近7天采购单，别太多，先看前20条"])
def test_purchase_metrics_are_distinct_in_model_options(role, question):
    catalog = Path(decision.__file__).resolve().parents[1] / "data" / "factory-intent-catalog.json"
    rows = json.loads(catalog.read_text(encoding="utf-8"))["canonical_intents"]
    by_code = {row["intent_code"]: row for row in rows if row["is_active"]}
    options = [by_code[code] for code in (
        "PURCHASE_ORDER_LIST", "PURCHASE_ORDER_PERIOD_SUMMARY", "ORDER_LIST",
        "PURCHASE_FINANCE_APPROVE", "PROCUREMENT_ORDER_CREATE"
    )]
    messages = decision.build_choice_messages(question, role, options)
    shortlist = decision.build_shortlist_messages(question, role, options)
    state, choices = fallback_combo.build_aliyun_intent_prompt(
        decision.DecisionMatcher(), question, role, options, None
    )
    criteria = dict(choices)
    assert "采购财务审核" in criteria["PURCHASE_FINANCE_APPROVE"]
    assert "一键采购下单" in criteria["PROCUREMENT_ORDER_CREATE"]
    assert "销售订单" in criteria["ORDER_LIST"]
    assert "列出已有采购单" in criteria["PURCHASE_ORDER_LIST"]
    assert "单数是筛选后总数" in criteria["PURCHASE_ORDER_LIST"]
    assert "仅查单数选采购订单查询" in criteria["PURCHASE_ORDER_PERIOD_SUMMARY"]
    for prompt in (messages[1]["content"], state,
                   "\n".join(msg["content"] for msg in shortlist)):
        assert question in prompt
        lines = prompt.splitlines()
        count = next(line for line in lines if "PURCHASE_ORDER_LIST" in line)
        amount = next(line for line in lines if "PURCHASE_ORDER_PERIOD_SUMMARY" in line)
        assert "按下单日期" in count and "明细或单数" in count and "单数是筛选后总数" in count
        assert "列出已有采购单" in count and "最近几天的前几条" in count
        assert "按下单月份" in amount
        assert "未税采购金额" in amount and "仅查单数选采购订单查询" in amount
        assert "销售订单" in prompt
