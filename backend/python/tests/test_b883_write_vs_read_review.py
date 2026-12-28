"""B883: write-vs-read disambiguation review when rerank degrades and write narrowly beats read."""
from __future__ import annotations

import asyncio

import pytest

from ai.config import AIConfig
from ai.matcher.candidates import BlendRetriever
from ai.matcher.decision import (
    DecisionMatcher, PURPOSE_SOURCE, RequestPurpose, WRITE_VS_READ_NAME,
    _CHOICE_OPTION_DESCRIPTIONS, _ORDER_OPTION_DESCRIPTIONS,
    build_choice_messages, build_write_vs_read_prompt, intent_text,
)
from ai.orchestrator import Orchestrator
from common import llm_router

ROWS = [
    {"id": "1", "intent_code": "WORK_PROCESS_TASK_COMPLETE", "intent_name": "完成工序报工",
     "description": "登记或完成工序任务报工", "keywords": None, "intent_category": "PRODUCTION",
     "business_type": "FACTORY", "factory_id": None, "is_active": True, "sensitivity_level": "HIGH"},
    {"id": "2", "intent_code": "REPORT_PRODUCTION", "intent_name": "产量报表",
     "description": "查询报工产量统计报表", "keywords": None, "intent_category": "REPORT",
     "business_type": "FACTORY", "factory_id": None, "is_active": True, "sensitivity_level": "LOW"},
    {"id": "3", "intent_code": "PRODUCTION_BATCH_COUNT_QUERY", "intent_name": "生产批次数查询",
     "description": "查询生产批次数", "keywords": None, "intent_category": "REPORT",
     "business_type": "FACTORY", "factory_id": None, "is_active": True, "sensitivity_level": "LOW"},
]
CODES = [r["intent_code"] for r in ROWS]


class _FakeCand:
    def __init__(self, code: str, score: float = 0.5):
        self.intentCode = code
        self.score = score


class _FakeRetriever(BlendRetriever):
    def __init__(self):
        pass

    async def match(self, query, factoryId=None, businessType=None, top_k=None):
        return [_FakeCand(c) for c in CODES]


class _FailingRerank:
    async def scores(self, query, docs):
        return None


class _HealthyRerank:
    async def scores(self, query, docs):
        return [0.9, 0.7, 0.4]


class _LegacyMustNotRun:
    async def match(self, *a, **k):
        raise AssertionError("legacy matcher must not run")


class _StubMatcher(DecisionMatcher):
    def __init__(self, purpose_source: str = "none"):
        super().__init__()
        self._purpose_source = purpose_source

    async def shortlist(self, query, role, visible, history=None):
        return list(CODES)

    async def request_purpose(self, query, role, history=None):
        PURPOSE_SOURCE.set(self._purpose_source)
        return RequestPurpose.CURRENT


def _make_orch(rerank_client, *, candidates="rerank", purpose_source="none"):
    cfg = AIConfig(
        decision_business_types="FACTORY",
        decision_special_options=True,
        decision_fallback="combo",
        decision_candidates=candidates,
        luna_ask_threshold_aggressive=0.40,
        luna_read_threshold=0.15,
        luna_margin=0.30,
        luna_write_threshold=0.40,
    )
    return Orchestrator(
        semantic_matcher=_FakeRetriever(),
        classifier_matcher=_FakeRetriever(),
        llm_matcher=_LegacyMustNotRun(),
        decision_matcher=_StubMatcher(purpose_source=purpose_source),
        candidate_retriever=_FakeRetriever(),
        rerank_client=rerank_client,
        config=cfg,
    )


def _wire_luna(monkeypatch, intent_dist, review_dist=None, *, review_error=None):
    calls = []
    monkeypatch.setattr(llm_router, "decision_choice_enabled", lambda: True)
    monkeypatch.setattr(llm_router, "decision_choice_available", lambda: True)
    monkeypatch.setattr(llm_router, "aliyun_decision_enabled", lambda: False)

    async def choice(messages, choices, *, name="intent", timeout=6.0):
        calls.append(name)
        if name == WRITE_VS_READ_NAME:
            if review_error is not None:
                raise review_error
            return {k: review_dist[k] for k, _ in choices}
        return {v: intent_dist.get(d.split("：", 1)[0], 0.0) for v, d in choices}

    async def predicate(*a, **k):
        return 0.07

    monkeypatch.setattr(llm_router, "call_decision_choice", choice)
    monkeypatch.setattr(llm_router, "call_decision_predicate", predicate)
    return calls


# Exact score shape from B883-DIAG-1218.md: write .48 > read .32 (gap 0.16 < margin 0.30).
B883_DIST = {
    "WORK_PROCESS_TASK_COMPLETE": 0.48,
    "REPORT_PRODUCTION": 0.32,
    "PRODUCTION_BATCH_COUNT_QUERY": 0.05,
    "NONE": 0.02,
    "CLARIFY": 0.01,
}


def test_b883_rerank_fallback_reroutes_query_to_read_intent(monkeypatch):
    calls = _wire_luna(monkeypatch, B883_DIST, {"READ": 0.91, "WRITE": 0.05, "AMBIGUOUS": 0.04})
    orch = _make_orch(_FailingRerank())
    res = asyncio.run(orch.match("报工产量统计", "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent", WRITE_VS_READ_NAME]
    assert res.requiresConfirmation is False
    assert res.bestMatch is not None and res.bestMatch.intentCode == "REPORT_PRODUCTION"
    assert res.timingMs["rerankFallback"] == 1
    assert res.timingMs["writeVsReadReview"] == 1
    assert res.timingMs["writeVsReadReroutedRead"] == 1
    assert res.timingMs["purposeReadOnly"] == 1
    assert "lunaWriteToConfirm" not in res.timingMs


def test_b883_rerank_fallback_keeps_genuine_write_for_confirmation(monkeypatch):
    calls = _wire_luna(monkeypatch, B883_DIST, {"READ": 0.05, "WRITE": 0.90, "AMBIGUOUS": 0.05})
    orch = _make_orch(_FailingRerank())
    res = asyncio.run(orch.match("完成工序报工", "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent", WRITE_VS_READ_NAME]
    assert res.requiresConfirmation is False
    assert res.bestMatch is not None and res.bestMatch.intentCode == "WORK_PROCESS_TASK_COMPLETE"
    assert res.timingMs["writeVsReadReview"] == 1
    assert res.timingMs["writeVsReadKeptWrite"] == 1
    assert res.timingMs["lunaWriteToConfirm"] == 1


@pytest.mark.parametrize("review_dist,review_error", [
    ({"READ": 0.20, "WRITE": 0.25, "AMBIGUOUS": 0.55}, None),
    ({"READ": 0.45, "WRITE": 0.45, "AMBIGUOUS": 0.10}, None),  # tie -> AMBIGUOUS
    (None, RuntimeError("timeout")),                           # unavailable -> fail safe
])
def test_b883_ambiguous_or_failed_review_fails_safe_to_clarification(monkeypatch, review_dist, review_error):
    calls = _wire_luna(monkeypatch, B883_DIST, review_dist, review_error=review_error)
    orch = _make_orch(_FailingRerank())
    res = asyncio.run(orch.match("报工", "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent", WRITE_VS_READ_NAME]
    assert res.requiresConfirmation is True
    assert res.bestMatch is None
    assert res.timingMs["writeVsReadClarify"] == 1
    assert res.timingMs["decisionClarify"] == 1
    assert {c.intentCode for c in res.topCandidates[:2]} == {"WORK_PROCESS_TASK_COMPLETE", "REPORT_PRODUCTION"}


def test_b883_skips_review_when_rerank_healthy_or_write_margin_large(monkeypatch):
    # Healthy rerank -> no extra call.
    calls = _wire_luna(monkeypatch, B883_DIST)
    orch_healthy = _make_orch(_HealthyRerank())
    res1 = asyncio.run(orch_healthy.match("报工", "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))
    assert calls == ["intent"]
    assert res1.bestMatch is not None and res1.bestMatch.intentCode == "WORK_PROCESS_TASK_COMPLETE"
    assert "writeVsReadReview" not in res1.timingMs

    # Rerank failed, but write leads read by >= margin (0.80 - 0.15 = 0.65 >= 0.30) -> no extra call.
    decisive_write = {
        "WORK_PROCESS_TASK_COMPLETE": 0.80,
        "REPORT_PRODUCTION": 0.15,
        "NONE": 0.02,
        "CLARIFY": 0.01,
    }
    calls2 = _wire_luna(monkeypatch, decisive_write)
    orch_fail = _make_orch(_FailingRerank())
    res2 = asyncio.run(orch_fail.match("把工序完成报工提交", "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))
    assert calls2 == ["intent"]
    assert res2.bestMatch is not None and res2.bestMatch.intentCode == "WORK_PROCESS_TASK_COMPLETE"
    assert "writeVsReadReview" not in res2.timingMs


# Live 47 log shape (corr=3150c389-6393-4b0f-8357-5d0f5f2eabf4):
# healthy rerank, shortlist=ok, purpose_source=workspace, overconfident write vs low read.
B883_LIVE_47_DIST = {
    "WORK_PROCESS_TASK_COMPLETE": 0.9958,
    "REPORT_PRODUCTION": 0.0038,
    "PRODUCTION_BATCH_COUNT_QUERY": 0.0002,
    "NONE": 0.0001,
    "CLARIFY": 0.0001,
}


@pytest.mark.parametrize("query", ["报工产量统计", "今日报工产量", "本月生产报工汇总"])
@pytest.mark.parametrize("purpose_source", ["workspace", "workspace_decision_fallback"])
def test_b883_workspace_overconfident_write_reroutes_read_stats_to_read(monkeypatch, query, purpose_source):
    calls = _wire_luna(monkeypatch, B883_LIVE_47_DIST, {"READ": 0.94, "WRITE": 0.04, "AMBIGUOUS": 0.02})
    orch = _make_orch(_HealthyRerank(), purpose_source=purpose_source)
    res = asyncio.run(orch.match(query, "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent", WRITE_VS_READ_NAME]
    assert res.requiresConfirmation is False
    assert res.bestMatch is not None and res.bestMatch.intentCode == "REPORT_PRODUCTION"
    assert "rerankFallback" not in res.timingMs
    assert res.timingMs["writeVsReadReview"] == 1
    assert res.timingMs["writeVsReadReroutedRead"] == 1
    assert res.timingMs["purposeReadOnly"] == 1
    assert "lunaWriteToConfirm" not in res.timingMs


@pytest.mark.parametrize("query", ["完成报工", "给一车间报工50kg"])
def test_b883_workspace_overconfident_write_keeps_genuine_write_confirmation(monkeypatch, query):
    calls = _wire_luna(monkeypatch, B883_LIVE_47_DIST, {"READ": 0.03, "WRITE": 0.95, "AMBIGUOUS": 0.02})
    orch = _make_orch(_HealthyRerank(), purpose_source="workspace")
    res = asyncio.run(orch.match(query, "F006", "FACTORY", "u1", "operator", ROWS, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent", WRITE_VS_READ_NAME]
    assert res.requiresConfirmation is False
    assert res.bestMatch is not None and res.bestMatch.intentCode == "WORK_PROCESS_TASK_COMPLETE"
    assert "rerankFallback" not in res.timingMs
    assert res.timingMs["writeVsReadReview"] == 1
    assert res.timingMs["writeVsReadKeptWrite"] == 1
    assert res.timingMs["lunaWriteToConfirm"] == 1


def test_b883_workspace_skips_review_when_no_read_candidate_exists(monkeypatch):
    write_only = [ROWS[0]]
    calls = _wire_luna(monkeypatch, {"WORK_PROCESS_TASK_COMPLETE": 0.99, "NONE": 0.01})
    orch = _make_orch(_HealthyRerank(), purpose_source="workspace")
    res = asyncio.run(orch.match("完成报工", "F006", "FACTORY", "u1", "operator", write_only, [], 0.5, ask_policy="AGGRESSIVE"))

    assert calls == ["intent"]
    assert res.bestMatch is not None and res.bestMatch.intentCode == "WORK_PROCESS_TASK_COMPLETE"
    assert "writeVsReadReview" not in res.timingMs


def test_b883_option_outlines_disambiguate_within_choice_window():
    write_row = {
        "intent_code": "WORK_PROCESS_TASK_COMPLETE", "intent_name": "完成工序",
        "description": "车间操作工报工：某道工序或某个产品做完了，并报产量（做了多少箱、多少斤）。",
    }
    read_row = {
        "intent_code": "REPORT_PRODUCTION", "intent_name": "生产报表",
        "description": "生成生产相关统计报表",
    }
    assert "生产报表" in _ORDER_OPTION_DESCRIPTIONS["WORK_PROCESS_TASK_COMPLETE"]
    assert "完成工序" in _CHOICE_OPTION_DESCRIPTIONS["REPORT_PRODUCTION"]
    assert "只查报工或产量统计用生产报表" in intent_text(write_row)[:60]
    assert "查看或统计报工产量报表" in intent_text(read_row)[:60]
    msgs = build_choice_messages("报工产量统计", "operator", [write_row, read_row])
    assert "只查报工或产量统计用生产报表" in msgs[1]["content"]
    assert "查看或统计报工产量报表" in msgs[1]["content"]
    state, choices = build_write_vs_read_prompt("报工产量统计", "operator", write_row, [read_row])
    assert "READ" in state and "WRITE" in state and "AMBIGUOUS" in state
    assert {k for k, _ in choices} == {"READ", "WRITE", "AMBIGUOUS"}
