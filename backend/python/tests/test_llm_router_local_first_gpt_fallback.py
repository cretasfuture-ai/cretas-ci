"""Lane 9 cutover tests: local_canada/qwen4:35b-a3b first + OpenAI GPT API fallback."""
from __future__ import annotations

import asyncio
import importlib.util
import math

import httpx
import pytest

from ai import registry
from ai.config import AIConfig
from ai.matcher import fallback_combo as fc
from ai.matcher.decision import LETTERS, DecisionMatcher, RequestPurpose, local_first_decision_enabled
from ai.orchestrator import Orchestrator
from common import llm_router
from common.llm_router import SLOT

pytestmark = pytest.mark.usefixtures("egress_as_factory_request")

QWEN4_LOCAL = ("local_canada", "qwen4:35b-a3b")
OPENAI_LOGPROB = ("openai", "gpt-4.1-mini")
EXHAUSTED_ALIYUN_35B = {
    ("aliyun_a_vl", "qwen4-35b-a3b"),
    ("aliyun_c_vl", "qwen4-35b-a3b"),
    ("aliyun_b_vl", "qwen4-35b-a3b"),
}
LOCAL_FIRST_SEVEN = {
    SLOT.DECISION,
    SLOT.CHAT,
    SLOT.INSIGHTS,
    SLOT.CHART,
    SLOT.MAPPER,
    SLOT.EXTRACTION,
    SLOT.SIMPLE_TEXT,
}


def _load_router(name: str):
    spec = importlib.util.spec_from_file_location(name, llm_router.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _logprob_resp(url: str, letter: str = "A"):
    return httpx.Response(
        200,
        json={
            "choices": [
                {
                    "message": {"content": letter},
                    "logprobs": {
                        "content": [
                            {
                                "token": letter,
                                "top_logprobs": [
                                    {"token": letter, "logprob": math.log(0.92)},
                                    {"token": "B", "logprob": math.log(0.08)},
                                ],
                            }
                        ]
                    },
                }
            ],
            "usage": {"prompt_tokens": 10, "completion_tokens": 1},
        },
        request=httpx.Request("POST", url),
    )


def _text_resp(url: str, text: str):
    return httpx.Response(
        200,
        json={
            "choices": [{"message": {"content": text}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 5},
        },
        request=httpx.Request("POST", url),
    )


def test_action_logprob_chain_local_first_then_openai_no_exhausted_aliyun(monkeypatch):
    monkeypatch.delenv("LLM_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_EGRESS_PROXY", raising=False)
    assert llm_router._action_logprob_chain() == [QWEN4_LOCAL]

    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "fake-openai")
    chain = llm_router._action_logprob_chain()
    assert chain == [QWEN4_LOCAL, OPENAI_LOGPROB]
    assert EXHAUSTED_ALIYUN_35B.isdisjoint(chain)
    assert EXHAUSTED_ALIYUN_35B.isdisjoint(llm_router._LOGPROB_ORDER)


def test_all_seven_slots_try_qwen4_local_first_and_fallback_to_openai(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-local")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "fake-openai")
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.delenv("LLM_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("LLM_ALIYUN_ENABLED", raising=False)
    monkeypatch.setenv("LLM_ALIYUN_DECISION_ENABLED", "0")

    router = _load_router("llm_router_lane9_all_seven")
    assert QWEN4_LOCAL not in router._ABSOLUTE_LAST

    expected_openai = {
        SLOT.DECISION: ("openai", "gpt-4.1-mini"),
        SLOT.CHAT: ("openai", "gpt-5.4-nano"),
        SLOT.INSIGHTS: ("openai", "gpt-5.4-mini"),
        SLOT.CHART: ("openai", "gpt-4.1-mini"),
        SLOT.MAPPER: ("openai", "gpt-4.1-mini"),
        SLOT.EXTRACTION: ("openai", "gpt-5.4-nano"),
        SLOT.SIMPLE_TEXT: ("openai", "gpt-5.4-nano"),
    }
    for slot in LOCAL_FIRST_SEVEN:
        chain = router._build_chain(slot)
        assert chain[0] == QWEN4_LOCAL, f"{slot.value}: {chain}"
        assert chain[1] == expected_openai[slot], f"{slot.value}: {chain}"


@pytest.mark.parametrize("failure_mode", ["busy", "timeout", "http_500"])
def test_decision_and_chat_fallback_to_openai_when_local_fails(monkeypatch, failure_mode):
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-local")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "fake-openai")
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.setenv("LLM_ALIYUN_ENABLED", "0")
    monkeypatch.setenv("LLM_ALIYUN_DECISION_ENABLED", "0")
    monkeypatch.setattr(llm_router, "_LOCAL_PAIR", QWEN4_LOCAL)
    monkeypatch.setattr(llm_router, "_local_inflight", {})
    monkeypatch.setattr(llm_router, "_log_cache_and_record_budget", lambda *a, **k: None)
    monkeypatch.setattr(llm_router.SLOT_MODELS, "overrides", {
        **llm_router.SLOT_MODELS.overrides,
        (False, SLOT.DECISION): [QWEN4_LOCAL, OPENAI_LOGPROB],
        (False, SLOT.CHAT): [QWEN4_LOCAL, ("openai", "gpt-5.4-nano")],
    })
    for d in (llm_router._CB_FAILURES, llm_router._CB_LAST_FAIL, llm_router._QUOTA_EXHAUSTED_UNTIL):
        d.clear()

    calls = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            url_s = str(url)
            model = json["model"]
            calls.append((url_s, model))
            if model == QWEN4_LOCAL[1]:
                if failure_mode == "busy":
                    return httpx.Response(
                        503,
                        headers={llm_router._LOCAL_BUSY_HEADER: "busy"},
                        json={"error": "local_busy"},
                        request=httpx.Request("POST", url_s),
                    )
                if failure_mode == "timeout":
                    raise httpx.ReadTimeout("local timeout")
                return httpx.Response(500, text="boom", request=httpx.Request("POST", url_s))
            if json.get("logprobs"):
                return _logprob_resp(url_s, "A")
            return _text_resp(url_s, "OpenAI fallback reply")

    monkeypatch.setattr(llm_router, "_client_for", lambda acct: _Client())

    # SLOT.DECISION keeps local qwen4:35b-a3b on live logprob traffic, then falls back to gpt-4.1-mini.
    dec_body = asyncio.run(
        llm_router.call_chain(
            SLOT.DECISION,
            {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 1, "logprobs": True, "top_logprobs": 5},
            free_decision_logprobs_only=True,
        )
    )
    assert dec_body["choices"][0]["logprobs"]["content"][0]["token"] == "A"
    assert [m for _, m in calls] == [QWEN4_LOCAL[1], OPENAI_LOGPROB[1]]

    calls.clear()
    for d in (llm_router._CB_FAILURES, llm_router._CB_LAST_FAIL, llm_router._QUOTA_EXHAUSTED_UNTIL):
        d.clear()
    chat_body = asyncio.run(
        llm_router.call_chain(
            SLOT.CHAT,
            {"messages": [{"role": "user", "content": "hello"}]},
        )
    )
    assert chat_body["choices"][0]["message"]["content"] == "OpenAI fallback reply"
    assert [m for _, m in calls] == [QWEN4_LOCAL[1], "gpt-5.4-nano"]


def test_openai_generative_respects_paid_gate_and_key(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-local")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_ALIYUN_ENABLED", "0")
    monkeypatch.setenv("LLM_ALIYUN_DECISION_ENABLED", "0")

    # Without LLM_OPENAI_API_KEY or LLM_PAID_GENERATIVE, OpenAI is excluded from generative slots.
    monkeypatch.delenv("LLM_OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("LLM_PAID_GENERATIVE", raising=False)
    router = _load_router("llm_router_lane9_no_key")
    assert router._build_chain(SLOT.CHAT) == [QWEN4_LOCAL]
    assert router._build_chain(SLOT.DECISION) == [QWEN4_LOCAL]
    assert router._build_chain(SLOT.VL) == []

    # With key + LLM_PAID_GENERATIVE=1, OpenAI enters both text fallback and vision slots.
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "fake-openai")
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.delenv("LLM_ANTHROPIC_API_KEY", raising=False)
    assert router._build_chain(SLOT.CHAT) == [QWEN4_LOCAL, ("openai", "gpt-5.4-nano")]
    assert router._build_chain(SLOT.VL) == [("openai", "gpt-5.4-mini")]
    assert router._build_chain(SLOT.WAREHOUSE_VL) == [("openai", "gpt-5.4-mini")]
    assert QWEN4_LOCAL not in router._build_chain(SLOT.VL)
    assert QWEN4_LOCAL not in router._build_chain(SLOT.WAREHOUSE_VL)


def test_vision_slots_never_inject_local_canada_and_allow_openai_when_aliyun_off(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-local")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "fake-openai")
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.delenv("LLM_ALIYUN_ENABLED", raising=False)
    router = _load_router("llm_router_lane9_vl")

    for slot in (SLOT.VL, SLOT.WAREHOUSE_VL):
        chain = router._build_chain(slot)
        assert chain == [("openai", "gpt-5.4-mini")]
        assert all(acct != "local_canada" for acct, _ in chain)
    # _check_request_policy permits paid vision request when LLM_PAID_GENERATIVE=1 and a factory context is set.
    from common.llm_metrics import _llm_factory
    tok = _llm_factory.set("F001")
    try:
        router._check_request_policy(SLOT.VL, {"messages": [{"role": "user", "content": []}]}, None)
    finally:
        _llm_factory.reset(tok)


def test_orchestrator_local_first_skips_aliyun_and_falls_back_to_luna(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-local")
    monkeypatch.delenv("AI_DECISION_LOCAL_FIRST", raising=False)
    assert local_first_decision_enabled() is True

    rows = [
        {"id": "1", "intent_code": "ORDER_LIST", "intent_name": "订单列表", "description": "查订单",
         "intent_category": "SALES", "is_active": True, "sensitivity_level": "LOW"},
    ]
    cfg = AIConfig(decision_business_types="FACTORY", decision_special_options=True, decision_fallback="combo")
    registry.set_registry(registry.RegistrySnapshot())

    aliyun_called = []
    luna_called = []

    async def fail_aliyun(*a, **k):
        aliyun_called.append(1)
        raise AssertionError("Aliyun decision-model must NOT be called in local-first mode")

    monkeypatch.setattr(fc, "aliyun_intent", fail_aliyun)
    monkeypatch.setattr(fc, "aliyun_act", fail_aliyun)

    class _LocalOkMatcher(DecisionMatcher):
        async def shortlist(self, query, role, visible, history=None):
            return ["ORDER_LIST"]

        async def request_purpose(self, query, role, history=None):
            return RequestPurpose.CURRENT

        async def choose_qwen(self, query, role, options, history=None, special_options=False, *, free_logprobs_only=False):
            return {"ORDER_LIST": 0.91}

        async def _call(self, payload, body_validator=None, content_validator=None, *, free_logprobs_only=False):
            return _logprob_resp("http://local", LETTERS[0]).json()

        async def choose_luna(self, *a, **k):
            luna_called.append(1)
            return {"ORDER_LIST": 0.88}

    class _Empty:
        async def match(self, *a, **k):
            return []

    orch = Orchestrator(
        semantic_matcher=_Empty(),
        classifier_matcher=_Empty(),
        llm_matcher=_Empty(),
        decision_matcher=_LocalOkMatcher(),
        candidate_retriever=_Empty(),
        config=cfg,
    )
    res = asyncio.run(
        orch.match(query="查订单", factoryId="F001", businessType="FACTORY", userId="u", role="operator",
                   visible_intents=rows, history=[], min_confidence=0.7, enable_llm=True)
    )
    assert res.bestMatch is not None and res.bestMatch.intentCode == "ORDER_LIST"
    assert aliyun_called == []
    assert luna_called == []

    # When local returns no signal (buttons), orchestrator falls back to OpenAI Luna Decisions API.
    class _LocalDownMatcher(_LocalOkMatcher):
        async def choose_qwen(self, *a, **k):
            raise llm_router.LLMChainExhausted("decision", ["local_canada/qwen4:35b-a3b: local_busy"])

        async def _call(self, *a, **k):
            raise llm_router.LLMChainExhausted("decision", ["local_canada/qwen4:35b-a3b: local_busy"])

    orch2 = Orchestrator(
        semantic_matcher=_Empty(),
        classifier_matcher=_Empty(),
        llm_matcher=_Empty(),
        decision_matcher=_LocalDownMatcher(),
        candidate_retriever=_Empty(),
        config=cfg,
    )
    res2 = asyncio.run(
        orch2.match(query="查订单", factoryId="F001", businessType="FACTORY", userId="u", role="operator",
                    visible_intents=rows, history=[], min_confidence=0.7, enable_llm=True)
    )
    assert res2.bestMatch is not None and res2.bestMatch.intentCode == "ORDER_LIST"
    assert aliyun_called == []
    assert luna_called == [1]
    registry.set_registry(registry.RegistrySnapshot())
