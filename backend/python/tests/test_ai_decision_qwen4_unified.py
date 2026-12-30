"""Unit tests for P1 AI_DECISION_UNIFIED structured routing + conditional escalation."""
from __future__ import annotations

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import pytest

from ai.config import AIConfig
from ai.dto import CandidateIntentDto, MatchMethod
from ai.matcher import qwen4_unified
from ai.orchestrator import Orchestrator


VISIBLE = [
    {"id": "1", "intent_code": "REPORT_PRODUCTION", "intent_name": "生产报表", "intent_category": "REPORT", "required_permission": "production:read", "description": "查询今日报工产量统计"},
    {"id": "2", "intent_code": "WORK_PROCESS_TASK_COMPLETE", "intent_name": "完成工序", "intent_category": "PRODUCTION", "sensitivity_level": "HIGH", "required_permission": "production:read_write", "description": "提交报工写入完成数量"},
    {"id": "3", "intent_code": "SKU_GROSS_MARGIN", "intent_name": "SKU毛利率查询", "intent_category": "REPORT", "required_permission": "finance:read", "description": "查询产品毛利率高低排行"},
    {"id": "4", "intent_code": "SALES_ORDER_CREATE", "intent_name": "新建销售订单", "intent_category": "DATA_OPERATION", "sensitivity_level": "HIGH", "required_permission": "sales:read_write", "description": "新增销售订单"},
    {"id": "5", "intent_code": "ORDER_STATUS", "intent_name": "订单状态", "intent_category": "QUERY", "required_permission": "sales:read", "description": "查询指定销售订单状态"},
    {"id": "6", "intent_code": "MATERIAL_BATCH_QUERY", "intent_name": "原料库存查询", "intent_category": "QUERY", "required_permission": "warehouse:read", "description": "查询原料库存余量"},
]


def _make_orch(*, unified: bool = True, unified_factories: str = "", escalate: bool = True, rerank_scores=None, rerank_fail=False):
    cfg = AIConfig(
        decision_business_types="FACTORY",
        decision_unified=unified,
        unified_factories=unified_factories,
        unified_escalation=escalate,
        decision_candidates="rerank" if (rerank_scores is not None or rerank_fail) else "shortlist",
    )
    sem = SimpleNamespace(match=AsyncMock(return_value=[
        CandidateIntentDto(intentCode=r["intent_code"], intentName=r["intent_name"], confidence=0.8) for r in VISIBLE
    ]))
    dm = SimpleNamespace(
        shortlist=AsyncMock(return_value=[r["intent_code"] for r in VISIBLE]),
        choose_luna=AsyncMock(return_value={"SKU_GROSS_MARGIN": 0.9}),
        choose=AsyncMock(return_value={"SKU_GROSS_MARGIN": 0.9}),
        request_purpose=AsyncMock(return_value=None),
    )
    rerank = None
    if rerank_scores is not None or rerank_fail:
        rerank = SimpleNamespace(
            scores=AsyncMock(return_value=None if rerank_fail else rerank_scores)
        )
    return Orchestrator(
        semantic_matcher=sem,
        classifier_matcher=None,
        llm_matcher=None,
        decision_matcher=dm,
        config=cfg,
        rerank_client=rerank,
    ), dm


def _llm_reply(obj):
    return {"choices": [{"message": {"content": json.dumps(obj, ensure_ascii=False)}}]}


def test_native_scores_are_only_used_on_verified_default_local_endpoint(monkeypatch):
    from common import ai_level_context, llm_router
    monkeypatch.setattr(llm_router, "decision_cloud_enabled", lambda: False)
    monkeypatch.setattr(ai_level_context, "configured_chain", lambda slot: None)
    monkeypatch.setattr(llm_router, "_LOCAL_PAIR", llm_router._LOCAL_QWEN4_PAIR)
    assert llm_router.local_decision_logprobs()
    monkeypatch.setattr(llm_router, "decision_cloud_enabled", lambda: True)
    assert not llm_router.local_decision_logprobs()
    monkeypatch.setattr(llm_router, "decision_cloud_enabled", lambda: False)
    monkeypatch.setattr(ai_level_context, "configured_chain", lambda slot: [("provider", "model")])
    assert not llm_router.local_decision_logprobs()
    monkeypatch.setattr(ai_level_context, "configured_chain", lambda slot: None)
    monkeypatch.setattr(llm_router, "_LOCAL_PAIR", ("local_canada", "other"))
    assert not llm_router.local_decision_logprobs()


@pytest.mark.asyncio
async def test_flag_off_never_calls_unified():
    orch, dm = _make_orch(unified=False)
    with patch("ai.matcher.qwen4_unified.decide_unified", new_callable=AsyncMock) as mock_u:
        res = await orch.match("毛利最低的产品", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    mock_u.assert_not_called()
    assert res is not None
    assert dm.choose.called or dm.choose_luna.called


@pytest.mark.asyncio
async def test_fast_path_single_call_clear_read():
    orch, _ = _make_orch(unified=True)
    call_mock = AsyncMock(return_value=_llm_reply({
        "purpose": "CURRENT",
        "read_or_write": "READ",
        "selected_intents": ["SKU_GROSS_MARGIN"],
        "confidence": "HIGH",
        "need_clarify": False,
        "clarify_question": None,
        "reason": "查询毛利最低产品",
    }))
    with patch("common.llm_router.call_chain", call_mock):
        res = await orch.match("毛利最低的产品有哪些", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    assert call_mock.call_count == 1
    assert call_mock.call_args[0][1]["reasoning_effort"] == "none"
    assert call_mock.call_args[0][1]["max_tokens"] == 160
    assert res.bestMatch is not None and res.bestMatch.intentCode == "SKU_GROSS_MARGIN"
    assert res.matchMethod == MatchMethod.LLM
    assert res.timingMs["unifiedDecision"] == 1
    assert res.timingMs["unifiedDecisionEscalated"] == 0
    assert res.timingMs["purposeReadOnly"] == 1


@pytest.mark.asyncio
async def test_escalation_on_write_vs_read_competition_b883():
    orch, _ = _make_orch(unified=True)
    # Pass 1 wrongly guesses WRITE with competing READ intents -> triggers effort=low escalation -> fixes to READ
    call_mock = AsyncMock(side_effect=[
        _llm_reply({
            "purpose": "CURRENT",
            "read_or_write": "WRITE",
            "selected_intents": ["WORK_PROCESS_TASK_COMPLETE"],
            "confidence": "HIGH",
            "need_clarify": False,
            "clarify_question": None,
            "reason": "报工",
        }),
        _llm_reply({
            "purpose": "CURRENT",
            "read_or_write": "READ",
            "selected_intents": ["REPORT_PRODUCTION"],
            "confidence": "HIGH",
            "need_clarify": False,
            "clarify_question": None,
            "reason": "查询今日报工产量属于只读",
        }),
    ])
    with patch("common.llm_router.call_chain", call_mock):
        res = await orch.match("查今天报工产量", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    assert call_mock.call_count == 2
    assert call_mock.call_args_list[0][0][1]["reasoning_effort"] == "none"
    assert call_mock.call_args_list[0][0][1]["max_tokens"] == 160
    assert call_mock.call_args_list[1][0][1]["reasoning_effort"] == "low"
    assert call_mock.call_args_list[1][0][1]["max_tokens"] == 384
    assert res.bestMatch is not None and res.bestMatch.intentCode == "REPORT_PRODUCTION"
    assert res.timingMs["unifiedDecisionEscalated"] == 1


def test_should_escalate_triggers():
    by_code = {r["intent_code"]: r for r in VISIBLE}
    high_read = qwen4_unified.ParsedUnifiedDecision("CURRENT", "READ", ["SKU_GROSS_MARGIN"], "HIGH", False, None, "")
    med_read = qwen4_unified.ParsedUnifiedDecision("CURRENT", "READ", ["SKU_GROSS_MARGIN"], "MEDIUM", False, None, "")
    amb_rw = qwen4_unified.ParsedUnifiedDecision("CURRENT", "AMBIGUOUS", ["SKU_GROSS_MARGIN"], "HIGH", False, None, "")
    multi = qwen4_unified.ParsedUnifiedDecision("CURRENT", "READ", ["SKU_GROSS_MARGIN", "ORDER_STATUS"], "HIGH", False, None, "")

    assert qwen4_unified.should_escalate(med_read, by_code, VISIBLE)[0] is True
    assert qwen4_unified.should_escalate(amb_rw, by_code, VISIBLE)[0] is True
    assert qwen4_unified.should_escalate(high_read, by_code, VISIBLE, rerank_degraded=True) == (True, "rerank_degraded")
    assert qwen4_unified.should_escalate(high_read, by_code, VISIBLE, rerank_margin=0.05, rerank_margin_threshold=0.12) == (True, "narrow_rerank_margin")
    assert qwen4_unified.should_escalate(high_read, by_code, VISIBLE, rerank_margin=0.05, rerank_margin_threshold=0.0) == (False, "fast_confident")
    assert qwen4_unified.should_escalate(multi, by_code, VISIBLE) == (True, "multi_intent")
    assert qwen4_unified.should_escalate(high_read, by_code, VISIBLE, rerank_margin=0.35) == (False, "fast_confident")


@pytest.mark.asyncio
async def test_clarification_returns_question_and_requires_confirmation():
    orch, _ = _make_orch(unified=True)
    call_mock = AsyncMock(return_value=_llm_reply({
        "purpose": "UNRESOLVED",
        "read_or_write": "AMBIGUOUS",
        "selected_intents": [],
        "confidence": "LOW",
        "need_clarify": True,
        "clarify_question": "请问您指的是哪个单据？",
        "reason": "指代不明",
    }))
    with patch("common.llm_router.call_chain", call_mock):
        res = await orch.match("帮我看看那个单子", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    assert res.requiresConfirmation is True
    assert res.bestMatch is None
    assert "单据" in (res.clarificationQuestion or "")
    assert res.timingMs["unifiedDecision"] == 1


@pytest.mark.asyncio
async def test_consultation_returns_none_result():
    orch, _ = _make_orch(unified=True)
    call_mock = AsyncMock(return_value=_llm_reply({
        "purpose": "CONSULTATION",
        "read_or_write": "READ",
        "selected_intents": [],
        "confidence": "HIGH",
        "need_clarify": False,
        "clarify_question": None,
        "reason": "咨询操作方法",
    }))
    with patch("common.llm_router.call_chain", call_mock):
        res = await orch.match("系统怎么新建销售订单？", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    assert res.bestMatch is None
    assert res.timingMs["decisionNone"] == 1
    assert res.conversationMessage


def test_parse_filters_hallucinated_codes():
    raw = json.dumps({
        "purpose": "CURRENT",
        "read_or_write": "READ",
        "selected_intents": ["FAKE_INTENT", "SKU_GROSS_MARGIN", "SKU_GROSS_MARGIN"],
        "confidence": "HIGH",
        "need_clarify": False,
    })
    parsed = qwen4_unified.parse_unified_response(raw, [r["intent_code"] for r in VISIBLE])
    assert parsed is not None
    assert parsed.selected_intents == ["SKU_GROSS_MARGIN"]


@pytest.mark.asyncio
async def test_llm_error_falls_back_cleanly():
    orch, dm = _make_orch(unified=True)
    with patch("common.llm_router.call_chain", AsyncMock(side_effect=RuntimeError("boom"))):
        res = await orch.match("毛利最低的产品有哪些", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", VISIBLE, [], 0.5)
    assert res is not None
    assert res.timingMs.get("unifiedDecisionFallback") == 1
    assert dm.choose.called or dm.choose_luna.called


def test_unified_enabled_for_factory_canary_scope():
    off = AIConfig(decision_unified=False, unified_factories="LIUSHANMEN,LSMDEMO")
    assert off.unified_enabled_for("LIUSHANMEN") is False
    assert off.unified_enabled_for("F001") is False

    all_on = AIConfig(decision_unified=True, unified_factories="")
    assert all_on.unified_enabled_for("LIUSHANMEN") is True
    assert all_on.unified_enabled_for("F001") is True
    assert all_on.unified_enabled_for(None) is True

    scoped = AIConfig(decision_unified=True, unified_factories="LIUSHANMEN, LSMDEMO")
    assert scoped.unified_enabled_for("LIUSHANMEN") is True
    assert scoped.unified_enabled_for("lsmdemo") is True
    assert scoped.unified_enabled_for("F001") is False
    assert scoped.unified_enabled_for("F006") is False
    assert scoped.unified_enabled_for(None) is False


def test_should_escalate_skips_when_already_clarifying():
    by_code = {r["intent_code"]: r for r in VISIBLE}
    clarify_with_q = qwen4_unified.ParsedUnifiedDecision(
        "UNRESOLVED", "AMBIGUOUS", [], "LOW", True, "请问是哪个单据？", ""
    )
    clarify_no_q = qwen4_unified.ParsedUnifiedDecision(
        "UNRESOLVED", "AMBIGUOUS", [], "LOW", True, None, ""
    )
    assert qwen4_unified.should_escalate(clarify_with_q, by_code, VISIBLE) == (False, "already_clarifying")
    assert qwen4_unified.should_escalate(clarify_no_q, by_code, VISIBLE) == (True, "low_or_medium_confidence")


def test_apply_slot_params_preserves_max_tokens_only_for_local_canada():
    from common import llm_router

    payload = {"messages": [{"role": "user", "content": "输出 JSON"}], "max_tokens": 160, "temperature": 0}
    local_out = llm_router._apply_slot_params(llm_router.SLOT.MAPPER, "local_canada", "qwen3:8b", payload)
    assert local_out.get("max_tokens") == 160

    cloud_out = llm_router._apply_slot_params(llm_router.SLOT.MAPPER, "aliyun_c_vl", "test-cloud-model", payload)
    assert "max_tokens" not in cloud_out


@pytest.mark.asyncio
async def test_orchestrator_respects_unified_top_k():
    many_intents = [
        {"id": str(i), "intent_code": f"INTENT_{i}", "intent_name": f"意图{i}", "intent_category": "QUERY", "required_permission": "sales:read", "description": f"描述{i}"}
        for i in range(20)
    ]
    cfg = AIConfig(decision_business_types="FACTORY", decision_unified=True, unified_top_k=10, decision_candidates="shortlist")
    assert cfg.unified_top_k == 10
    sem = SimpleNamespace(match=AsyncMock(return_value=[
        CandidateIntentDto(intentCode=r["intent_code"], intentName=r["intent_name"], confidence=0.8) for r in many_intents
    ]))
    dm = SimpleNamespace(
        shortlist=AsyncMock(return_value=[r["intent_code"] for r in many_intents]),
        choose_luna=AsyncMock(return_value={}),
        choose=AsyncMock(return_value={}),
        request_purpose=AsyncMock(return_value=None),
    )
    orch = Orchestrator(semantic_matcher=sem, classifier_matcher=None, llm_matcher=None, decision_matcher=dm, config=cfg)
    captured = {}

    async def fake_decide(**kwargs):
        captured["count"] = len(kwargs["candidates"])
        return None

    with patch("ai.matcher.qwen4_unified.decide_unified", side_effect=fake_decide):
        await orch.match("查询", "LIUSHANMEN", "FACTORY", "u1", "factory_super_admin", many_intents, [], 0.5)
    assert captured["count"] == 10


def test_read_mode_write_request_validates_write_intent_code():
    write_opts = {"SALES_ORDER_CREATE": "新建销售订单"}
    raw = json.dumps({
        "purpose": "WRITE_REQUEST",
        "read_or_write": "WRITE",
        "selected_intents": [],
        "write_intent_code": "SALES_ORDER_CREATE",
        "confidence": "HIGH",
        "need_clarify": False,
    })
    parsed = qwen4_unified.parse_unified_response(raw, ["SKU_GROSS_MARGIN"], write_options=write_opts)
    assert parsed is not None
    assert parsed.purpose == "WRITE_REQUEST"
    assert parsed.write_intent_code == "SALES_ORDER_CREATE"
    assert qwen4_unified.should_escalate(parsed, {}, VISIBLE, mode="READ") == (False, "read_mode_write_request")

    bad_raw = json.dumps({
        "purpose": "WRITE_REQUEST",
        "read_or_write": "WRITE",
        "selected_intents": [],
        "write_intent_code": "HALLUCINATED_WRITE",
        "confidence": "HIGH",
        "need_clarify": False,
    })
    bad_parsed = qwen4_unified.parse_unified_response(bad_raw, ["SKU_GROSS_MARGIN"], write_options=write_opts)
    assert bad_parsed is not None
    assert bad_parsed.write_intent_code is None


def test_build_messages_includes_mode_addendums():
    read_msgs = qwen4_unified.build_messages(
        "新建销售订单",
        "factory_super_admin",
        [{"intent_code": "ORDER_STATUS", "intent_name": "订单状态"}],
        mode="READ",
        write_options={"SALES_ORDER_CREATE": "新建销售订单"},
    )
    assert "咨询（只读 READ）" in read_msgs[0]["content"]
    assert "SALES_ORDER_CREATE" in read_msgs[1]["content"]

    op_msgs = qwen4_unified.build_messages(
        "新建销售订单",
        "factory_super_admin",
        [{"intent_code": "SALES_ORDER_CREATE", "intent_name": "新建销售订单"}],
        mode="OPERATE",
    )
    assert "操作（执行 OPERATE）" in op_msgs[0]["content"]


@pytest.mark.asyncio
async def test_orchestrator_uses_unified_router_in_read_mode_and_blocks_write():
    orch, _ = _make_orch(unified=True)
    read_rows = [r for r in VISIBLE if r["intent_code"] in ("ORDER_STATUS", "SKU_GROSS_MARGIN")]
    write_opts = {"SALES_ORDER_CREATE": "新建销售订单"}
    call_mock = AsyncMock(return_value=_llm_reply({
        "purpose": "WRITE_REQUEST",
        "read_or_write": "WRITE",
        "selected_intents": [],
        "write_intent_code": "SALES_ORDER_CREATE",
        "confidence": "HIGH",
        "need_clarify": False,
        "clarify_question": None,
        "reason": "用户要求新建订单",
    }))
    with patch("common.llm_router.call_chain", call_mock):
        res = await orch.match(
            "帮我新建一个销售订单",
            "LIUSHANMEN",
            "FACTORY",
            "u1",
            "factory_super_admin",
            read_rows,
            [],
            0.5,
            write_options=write_opts,
            mode="READ",
        )
    assert call_mock.call_count == 1
    assert res.readOnlyWriteRequest is not None
    assert res.readOnlyWriteRequest.intentCode == "SALES_ORDER_CREATE"
    assert res.timingMs["unifiedReadOnlyWriteBlocked"] == 1
    assert res.bestMatch is None


@pytest.mark.asyncio
async def test_local_shortlist_resolves_only_request_visible_ids(monkeypatch):
    from ai.matcher.decision import DecisionMatcher
    from common import llm_router, stage_decision

    monkeypatch.setattr(stage_decision, "requested", lambda: False)
    monkeypatch.setattr(llm_router, "local_decision_logprobs", lambda: True)
    matcher = DecisionMatcher()
    matcher._shortlist_native = AsyncMock(return_value=None)
    matcher._call = AsyncMock(return_value={"choices": [{"message": {
        "content": '{"candidates":[2,"2",0,99,"OTHER",1]}'}}]})
    rows = [{"intent_code": "ZZ", "intent_name": "乙"}, {"intent_code": "AA", "intent_name": "甲"}]
    assert await matcher.shortlist("question", "viewer", rows) == ["ZZ", "AA"]
    prompt = matcher._call.await_args.args[0]["messages"][0]["content"]
    assert "1 甲" in prompt and "2 乙" in prompt
    assert await matcher.shortlist("question", "viewer", rows[1:]) == ["AA"]
    matcher._call.return_value = {"choices": [{"message": {"content": "broken"}}]}
    assert await matcher.shortlist("question", "viewer", rows) is None
