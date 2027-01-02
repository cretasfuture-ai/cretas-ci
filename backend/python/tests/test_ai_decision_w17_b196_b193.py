"""Wave-17B unit tests: B196 suspended-task shortlist retention & B193 scheduling/rank scopes."""
from dataclasses import replace
from unittest.mock import AsyncMock, MagicMock
import pytest

from ai.config import default_config
from ai.matcher.decision import _local_labels, intent_text
from ai.orchestrator import Orchestrator


def _row(code, name, description="", factory_id=None):
    return {
        "id": code,
        "intent_code": code,
        "intent_name": name,
        "intent_category": "PRODUCTION",
        "description": description,
        "factory_id": factory_id,
    }


def test_scheduling_and_line_rank_scopes_disambiguate_runtime_prompts():
    sched = _row("SCHEDULING_LIST", "排产列表")
    rank = _row("PRODUCTION_LINE_OUTPUT_RANK", "产线产出排名")
    sched_text = intent_text(sched)
    rank_text = intent_text(rank)
    assert "排班计划" in sched_text and "排产情况" in sched_text
    assert "不查排班或排产计划" in rank_text
    labels = _local_labels([sched, rank])
    assert any("排产情况" in lbl for lbl in labels)
    assert any("不查排班或排产计划" in lbl for lbl in labels)


def test_factory_config_agent_and_shipment_stats_scopes_disambiguate():
    cfg = _row("FACTORY_CONFIG_AGENT", "工厂配置助手")
    ship = _row("SHIPMENT_STATS", "出货统计")
    cfg_text = intent_text(cfg)
    ship_text = intent_text(ship)
    assert "销售/采购统计口径" in cfg_text and "需预览确认" in cfg_text
    assert "按出货日期统计" in ship_text and "不修改销售统计口径配置" in ship_text
    labels = _local_labels([cfg, ship])
    assert any("销售/采购统计口径" in lbl for lbl in labels)
    assert any("不修改销售统计口径配置" in lbl for lbl in labels)


def test_batch_trace_by_customer_and_lineage_query_scopes_disambiguate():
    from ai.matcher.decision import build_choice_messages

    cust = _row("BATCH_TRACE_BY_CUSTOMER", "按客户日期追溯批次")
    lin = _row("LINEAGE_QUERY", "批次溯源查询")
    messages = build_choice_messages("9月20日发给上海连锁餐饮的酱卤牛肉是哪批原料做的", "sales_manager", [cust, lin])
    prompt = "\n".join(m["content"] for m in messages)
    assert "按客户名和出货日期反查生产批次" in prompt and "不需批次号" in prompt
    assert "仅已知具体批次号" in prompt
    cust_lbl, lin_lbl = _local_labels([cust, lin])
    assert "按客户名和出货日期反查生产批次" in cust_lbl and "不需批次号" in cust_lbl
    assert "仅已知具体批次号" in lin_lbl


@pytest.mark.asyncio
async def test_suspended_task_retained_in_decision_candidates_when_shortlist_drops_it(monkeypatch):
    visible = [
        _row("CONTEXT_CONTINUE", "继续"),
        _row("MATERIAL_BATCH_QUERY", "查原料批次"),
        _row("WORK_PROCESS_TASK_ASSIGN", "派工"),
        _row("WORK_PROCESS_TASK_COMPLETE", "工序报工"),
    ]
    cfg = replace(
        default_config,
        decision_k=3,
        decision_unified=False,
        decision_merged=False,
        decision_special_options=False,
        decision_candidates="shortlist",
    )
    orch = Orchestrator(
        semantic_matcher=MagicMock(),
        classifier_matcher=MagicMock(),
        llm_matcher=MagicMock(),
        decision_matcher=MagicMock(),
        candidate_retriever=MagicMock(),
        config=cfg,
    )
    orch.candidate_retriever.match = AsyncMock(return_value=[])
    orch.decision_matcher.shortlist = AsyncMock(
        return_value=["CONTEXT_CONTINUE", "MATERIAL_BATCH_QUERY", "WORK_PROCESS_TASK_ASSIGN"]
    )
    seen_options = []

    async def fake_choose(query, role, options, history=None, special_options=False, ask=False, ask_rules=None):
        seen_options.extend([str(o["intent_code"]) for o in options])
        return {"CONTEXT_CONTINUE": 0.4, "WORK_PROCESS_TASK_COMPLETE": 0.45, "MATERIAL_BATCH_QUERY": 0.05}

    orch.decision_matcher.choose_luna = AsyncMock(side_effect=fake_choose)
    orch.decision_matcher.request_purpose = AsyncMock(return_value=None)

    task_state = {
        "tasks": [
            {"level": 1, "intentCode": "WORK_PROCESS_TASK_COMPLETE", "missing": ["taskId"]},
            {"level": 2, "intentCode": "HIDDEN_NOT_VISIBLE", "missing": ["x"]},
        ]
    }
    await orch._match_decision(
        query="继续刚才的报工",
        factoryId="F006",
        businessType="FACTORY",
        role="factory_super_admin",
        visible_intents=visible,
        history=[],
        task_state=task_state,
    )
    assert "WORK_PROCESS_TASK_COMPLETE" in seen_options
    assert "HIDDEN_NOT_VISIBLE" not in seen_options
    assert len(seen_options) <= 3
