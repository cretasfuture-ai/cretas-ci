"""Unit tests for per-account calibrated Aurora ask thresholds (Optimization 4a)."""
from __future__ import annotations

import asyncio

import pytest

from ai import ask_policy
from ai.config import AIConfig
from ai.matcher.decision import ASK_KEY, DecisionMatcher, RequestPurpose
from ai.orchestrator import Orchestrator
from common import llm_router

ROWS = [
    {"id": "1", "intent_code": "MATERIAL_BATCH_QUERY", "intent_name": "原料批次查询", "description": "查原料批次",
     "keywords": None, "intent_category": "MATERIAL", "business_type": "FACTORY", "factory_id": None,
     "is_active": True, "sensitivity_level": "LOW"},
    {"id": "2", "intent_code": "TRACE_BATCH", "intent_name": "批次追溯", "description": "查批次来路",
     "keywords": None, "intent_category": "TRACE", "business_type": "FACTORY", "factory_id": None,
     "is_active": True, "sensitivity_level": "LOW"},
]
CODES = [r["intent_code"] for r in ROWS]
READ_DIST = {"MATERIAL_BATCH_QUERY": 0.65, "TRACE_BATCH": 0.25, "NONE": 0.05, "CLARIFY": 0.05}


class _Empty:
    async def match(self, *a, **k):
        return []


class _LegacyMustNotRun:
    async def match(self, *a, **k):
        raise AssertionError("legacy matcher must not run")


class _StubMatcher(DecisionMatcher):
    async def shortlist(self, query, role, visible, history=None):
        return list(CODES)

    async def request_purpose(self, query, role, history=None):
        return RequestPurpose.CURRENT


def _make_orch(config: AIConfig) -> Orchestrator:
    return Orchestrator(
        semantic_matcher=_Empty(),
        classifier_matcher=_Empty(),
        llm_matcher=_LegacyMustNotRun(),
        decision_matcher=_StubMatcher(),
        candidate_retriever=_Empty(),
        config=config,
    )


def _wire_luna(monkeypatch, *, served_by: str, p_ask: float, dist=None, read_set_dist=None):
    dist = READ_DIST if dist is None else dist
    monkeypatch.setattr(llm_router, "decision_choice_enabled", lambda: True)
    monkeypatch.setattr(llm_router, "decision_choice_available", lambda: True)

    async def choice(messages, choices, *, name="intent", timeout=6.0):
        if name == "read_set" and read_set_dist is not None:
            return {v: read_set_dist.get(v, 0.0) for v, _ in choices}
        return {v: dist.get(d.split("：", 1)[0], 0.0) for v, d in choices}

    async def predicate(instructions, text, *, name="needs_clarification", timeout=6.0):
        llm_router._note_served(*served_by.split("/", 1))
        return p_ask

    monkeypatch.setattr(llm_router, "call_decision_choice", choice)
    monkeypatch.setattr(llm_router, "call_decision_predicate", predicate)


def test_config_defaults_and_env_overrides(monkeypatch):
    monkeypatch.delenv("AI_DECISION_AURORA_ASK_THRESHOLD_AGGRESSIVE", raising=False)
    monkeypatch.delenv("AI_DECISION_AURORA_ASK_THRESHOLD_CONSERVATIVE", raising=False)
    cfg = AIConfig.from_env()
    assert cfg.aurora_ask_threshold_aggressive == pytest.approx(0.80)
    assert cfg.aurora_ask_threshold_conservative == pytest.approx(0.10)

    monkeypatch.setenv("AI_DECISION_AURORA_ASK_THRESHOLD_AGGRESSIVE", "0.72")
    monkeypatch.setenv("AI_DECISION_AURORA_ASK_THRESHOLD_CONSERVATIVE", "0.18")
    cfg2 = AIConfig.from_env()
    assert cfg2.aurora_ask_threshold_aggressive == pytest.approx(0.72)
    assert cfg2.aurora_ask_threshold_conservative == pytest.approx(0.18)

    # Empty string cleanly disables override.
    monkeypatch.setenv("AI_DECISION_AURORA_ASK_THRESHOLD_AGGRESSIVE", "")
    monkeypatch.setenv("AI_DECISION_AURORA_ASK_THRESHOLD_CONSERVATIVE", "  ")
    cfg3 = AIConfig.from_env()
    assert cfg3.aurora_ask_threshold_aggressive is None
    assert cfg3.aurora_ask_threshold_conservative is None


def test_effective_ask_threshold_by_account():
    cfg = AIConfig(
        luna_ask_threshold=0.30,
        luna_ask_threshold_aggressive=0.40,
        aurora_ask_threshold_conservative=0.10,
        aurora_ask_threshold_aggressive=0.80,
    )
    cons = ask_policy.tier_of(cfg, ask_policy.CONSERVATIVE)
    agg = ask_policy.tier_of(cfg, ask_policy.AGGRESSIVE)

    assert ask_policy.effective_ask_threshold(cfg, cons, "local_aurora_27b/gemma4-26b-a4b-iq3s:latest") == (0.10, True)
    assert ask_policy.effective_ask_threshold(cfg, agg, "local_aurora_27b/gemma4-26b-a4b-iq4nl") == (0.80, True)
    assert ask_policy.effective_ask_threshold(cfg, cons, "local_canada/qwen4:35b-a3b") == (0.30, False)
    assert ask_policy.effective_ask_threshold(cfg, agg, "local_canada/qwen4:35b-a3b") == (0.40, False)
    assert ask_policy.effective_ask_threshold(cfg, cons, "openai/gpt-6-luna") == (0.30, False)
    assert ask_policy.effective_ask_threshold(cfg, agg, "openai/gpt-6-luna") == (0.40, False)
    assert ask_policy.effective_ask_threshold(cfg, agg, None) == (0.40, False)

    disabled = AIConfig(
        luna_ask_threshold=0.30,
        luna_ask_threshold_aggressive=0.40,
        aurora_ask_threshold_conservative=None,
        aurora_ask_threshold_aggressive=None,
    )
    assert ask_policy.effective_ask_threshold(disabled, cons, "local_aurora_27b/gemma4") == (0.30, False)
    assert ask_policy.effective_ask_threshold(disabled, agg, "local_aurora_27b/gemma4") == (0.40, False)


@pytest.mark.parametrize("served_by,policy,p_ask,expect_confirm,expect_override", [
    # Aggressive: Aurora threshold 0.80 -> p_ask=0.65 executes on Aurora, asks on Canada/OpenAI.
    ("local_aurora_27b/gemma4-26b-a4b-iq3s:latest", "AGGRESSIVE", 0.65, False, True),
    ("local_aurora_27b/gemma4-26b-a4b-iq3s:latest", "AGGRESSIVE", 0.82, True, True),
    ("local_canada/qwen4:35b-a3b", "AGGRESSIVE", 0.65, True, False),
    ("openai/gpt-6-luna", "AGGRESSIVE", 0.65, True, False),
    # Conservative: Aurora threshold 0.10 -> p_ask=0.20 asks on Aurora, executes on Canada/OpenAI.
    ("local_aurora_27b/gemma4-26b-a4b-iq3s:latest", "CONSERVATIVE", 0.20, True, True),
    ("local_aurora_27b/gemma4-26b-a4b-iq3s:latest", "CONSERVATIVE", 0.05, False, True),
    ("local_canada/qwen4:35b-a3b", "CONSERVATIVE", 0.20, False, False),
    ("openai/gpt-6-luna", "CONSERVATIVE", 0.20, False, False),
])
def test_orchestrator_applies_aurora_ask_threshold_only_for_aurora(
    monkeypatch, served_by, policy, p_ask, expect_confirm, expect_override
):
    cfg = AIConfig(
        decision_business_types="FACTORY",
        decision_special_options=True,
        decision_fallback="combo",
        luna_ask_threshold=0.30,
        luna_ask_threshold_aggressive=0.40,
        aurora_ask_threshold_conservative=0.10,
        aurora_ask_threshold_aggressive=0.80,
    )
    orch = _make_orch(cfg)
    _wire_luna(monkeypatch, served_by=served_by, p_ask=p_ask)

    res = asyncio.run(orch.match(
        "查下这批原料", "F1", "FACTORY", "u1", "warehouse_worker", ROWS, [], 0.5, ask_policy=policy,
    ))
    assert res.requiresConfirmation is expect_confirm
    assert bool(res.timingMs.get("auroraAskThreshold")) is expect_override
    if not expect_confirm:
        assert res.bestMatch is not None and res.bestMatch.intentCode == "MATERIAL_BATCH_QUERY"


def test_multi_read_ask_threshold_guard_uses_aurora_override(monkeypatch):
    cfg = AIConfig(
        decision_business_types="FACTORY",
        decision_special_options=True,
        decision_fallback="combo",
        luna_ask_threshold_aggressive=0.40,
        aurora_ask_threshold_aggressive=0.80,
        multi_read_threshold=0.60,
    )
    orch = _make_orch(cfg)
    multi_dist = {"MATERIAL_BATCH_QUERY": 0.45, "TRACE_BATCH": 0.35, "NONE": 0.10, "CLARIFY": 0.10}
    combo_key = "MATERIAL_BATCH_QUERY+TRACE_BATCH"

    # p_ask=0.65: under Aurora aggressive (0.80), multi-read is allowed; under OpenAI (0.40), declined.
    _wire_luna(
        monkeypatch,
        served_by="local_aurora_27b/gemma4-26b-a4b-iq3s:latest",
        p_ask=0.65,
        dist=multi_dist,
        read_set_dist={combo_key: 0.90, "NONE": 0.10},
    )
    res_aurora = asyncio.run(orch.match(
        "查原料批次和追溯", "F1", "FACTORY", "u1", "warehouse_worker", ROWS, [], 0.5,
        ask_policy="AGGRESSIVE", multi_read=True,
    ))
    assert res_aurora.isMultiIntent is True and res_aurora.timingMs.get("multiReadExecute") == 1
    assert res_aurora.timingMs.get("auroraAskThreshold") == 1

    _wire_luna(
        monkeypatch,
        served_by="openai/gpt-6-luna",
        p_ask=0.65,
        dist=multi_dist,
        read_set_dist={combo_key: 0.90, "NONE": 0.10},
    )
    res_openai = asyncio.run(orch.match(
        "查原料批次和追溯", "F1", "FACTORY", "u1", "warehouse_worker", ROWS, [], 0.5,
        ask_policy="AGGRESSIVE", multi_read=True,
    ))
    assert res_openai.requiresConfirmation is True and not res_openai.isMultiIntent
    assert "auroraAskThreshold" not in res_openai.timingMs
