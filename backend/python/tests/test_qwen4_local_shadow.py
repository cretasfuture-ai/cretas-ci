"""Unit tests for local_canada/qwen4:35b-a3b _LOGPROB_VERIFIED registration and opt-in shadow A/B."""
from __future__ import annotations

import asyncio
import logging
import math
from unittest import mock

import pytest

from ai.matcher import decision as dec
from ai.matcher import local_shadow
from common import llm_router
from common.llm_metrics import llm_caller_context

pytestmark = pytest.mark.usefixtures("aliyun_enabled_offline", "egress_as_factory_request")

QWEN4_LOCAL = ("local_canada", "qwen4:35b-a3b")
SECRET_SENTINEL = "ULTRA_SECRET_QUERY_SENTINEL_9f8e7d6c"
SECRET_HISTORY = "SECRET_HISTORY_CUSTOMER_ACME_7788"
SECRET_ROLE = "SECRET_ROLE_SENTINEL"


def _logprob_body(pairs):
    return {
        "choices": [
            {
                "message": {"content": pairs[0][0] if pairs else ""},
                "logprobs": {
                    "content": [
                        {
                            "token": pairs[0][0] if pairs else "",
                            "top_logprobs": [{"token": tok, "logprob": lp} for tok, lp in pairs],
                        }
                    ]
                },
            }
        ]
    }


@pytest.fixture(autouse=True)
def _reset_shadow_state(monkeypatch):
    local_shadow._inflight = 0
    local_shadow._bg_tasks.clear()
    monkeypatch.delenv(local_shadow.ENV_ENABLED, raising=False)
    monkeypatch.delenv(local_shadow.ENV_FACTORIES, raising=False)
    monkeypatch.delenv(local_shadow.ENV_MAX_INFLIGHT, raising=False)
    monkeypatch.delenv(local_shadow.ENV_TIMEOUT_S, raising=False)
    monkeypatch.delenv(local_shadow.ENV_LOCAL_API_KEY, raising=False)
    yield
    local_shadow._inflight = 0
    local_shadow._bg_tasks.clear()


def test_qwen4_local_in_logprob_verified_but_not_logprob_order():
    assert QWEN4_LOCAL in llm_router._LOGPROB_VERIFIED
    evidence = llm_router._LOGPROB_VERIFIED[QWEN4_LOCAL]
    assert "47:11437" in evidence
    assert "gold300" in evidence
    # 2026-12-25 (Lane 9): cutover approved — promoted to first in _LOGPROB_ORDER and SLOT.DECISION.
    assert llm_router._LOGPROB_ORDER[0] == QWEN4_LOCAL
    assert llm_router._LOGPROB_ORDER[1] == ("openai", "gpt-4.1-mini")
    assert llm_router.SLOT_MODELS[llm_router.SLOT.DECISION][0] == QWEN4_LOCAL


def test_shadow_disabled_by_default_spawns_nothing(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-local-token")
    called = []

    async def fake_call(*args, **kwargs):
        called.append((args, kwargs))
        return _logprob_body([("A", -0.01)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)

    async def run():
        t1 = local_shadow.maybe_shadow_choice(
            [{"role": "user", "content": SECRET_SENTINEL}],
            [("A", "opt A"), ("B", "opt B")],
            {"A": 0.9, "B": 0.1},
        )
        t2 = local_shadow.maybe_shadow_predicate("rules", SECRET_SENTINEL, 0.8)
        assert t1 is None
        assert t2 is None
        assert len(local_shadow._bg_tasks) == 0

    asyncio.run(run())
    assert called == []


def test_shadow_noop_when_local_api_key_unset(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    called = []

    async def fake_call(*args, **kwargs):
        called.append((args, kwargs))
        return _logprob_body([("Y", -0.1)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)

    async def run():
        assert local_shadow.maybe_shadow_choice(
            [{"role": "user", "content": "q"}], [("A", "a")], {"A": 1.0}
        ) is None
        assert local_shadow.maybe_shadow_predicate("rules", "q", 0.7) is None

    asyncio.run(run())
    assert called == []


def test_shadow_factory_filter(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "1")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-local-token")
    monkeypatch.setenv(local_shadow.ENV_FACTORIES, "F001, F002")

    async def fake_call(payload, *, model, timeout):
        return _logprob_body([("Y", -0.1), ("N", -2.3)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)

    async def run():
        with llm_caller_context("ai_decision", factory_id="F999"):
            assert local_shadow.maybe_shadow_predicate("rules", "q", 0.8) is None
        with llm_caller_context("ai_decision", factory_id="F002"):
            task = local_shadow.maybe_shadow_predicate("rules", "q", 0.8)
            assert task is not None
            await task

    asyncio.run(run())


def test_shadow_choice_logs_structured_metrics_without_leaking_text(monkeypatch, caplog):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-bearer-secret-xyz")
    captured = {}

    async def fake_call(payload, *, model, timeout):
        captured["payload"] = payload
        captured["model"] = model
        captured["timeout"] = timeout
        return _logprob_body([("B", -0.001), ("A", -7.251), (" B", -9.001)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)
    caplog.set_level(logging.INFO, logger=local_shadow.__name__)

    async def run():
        task = local_shadow.maybe_shadow_choice(
            [{"role": "user", "content": f"{SECRET_SENTINEL} {SECRET_HISTORY} {SECRET_ROLE}"}],
            [(L, f"intent_{L}") for L in dec.LETTERS[:6]],
            {"A": 0.1, "B": 0.85, "C": 0.05},
        )
        assert task is not None
        await task

    asyncio.run(run())
    assert captured["model"] == "qwen4:35b-a3b"
    assert captured["payload"]["max_tokens"] == 1
    assert captured["payload"]["logprobs"] is True
    assert captured["payload"]["top_logprobs"] == 6
    assert local_shadow._inflight == 0

    text = caplog.text
    assert "local_shadow kind=choice agree=true luna_top=B local_top=B luna_p=0.850 local_p=" in text
    assert "ms=" in text
    assert SECRET_SENTINEL not in text
    assert SECRET_HISTORY not in text
    assert SECRET_ROLE not in text
    assert "fake-bearer-secret-xyz" not in text


def test_shadow_choice_caps_top_logprobs_at_20(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-token")
    seen_top = []

    async def fake_call(payload, *, model, timeout):
        seen_top.append(payload["top_logprobs"])
        return _logprob_body([("A", -0.1), ("B", -2.0)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)

    async def run():
        choices = [(chr(65 + i), f"opt{i}") for i in range(25)]
        task = local_shadow.maybe_shadow_choice(
            [{"role": "user", "content": "q"}],
            choices,
            {"A": 0.6, "B": 0.4},
        )
        assert task is not None
        await task

    asyncio.run(run())
    assert seen_top == [20]


def test_shadow_predicate_logs_structured_metrics_without_leaking_text(monkeypatch, caplog):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-bearer-secret-abc")
    captured = {}

    async def fake_call(payload, *, model, timeout):
        captured["payload"] = payload
        return _logprob_body([("Y", math.log(0.6)), (" Y", math.log(0.2)), ("N", math.log(0.2))])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", fake_call)
    caplog.set_level(logging.INFO, logger=local_shadow.__name__)

    async def run():
        task = local_shadow.maybe_shadow_predicate(
            dec.ASK_PREDICATE_RULES,
            f"role={SECRET_ROLE} history={SECRET_HISTORY} query={SECRET_SENTINEL}",
            0.25,
        )
        assert task is not None
        await task

    asyncio.run(run())
    assert captured["payload"]["max_tokens"] == 1
    assert captured["payload"]["logprobs"] is True
    assert captured["payload"]["top_logprobs"] == 10
    assert captured["payload"]["messages"][-1] == {
        "role": "assistant",
        "content": "答案：",
        "partial": True,
    }
    text = caplog.text
    # Luna=0.25 -> N, local=0.80 -> Y => agree=false
    assert "local_shadow kind=predicate agree=false luna_top=N local_top=Y luna_p=0.250 local_p=0.800 ms=" in text
    assert SECRET_SENTINEL not in text
    assert SECRET_HISTORY not in text
    assert SECRET_ROLE not in text
    assert "fake-bearer-secret-abc" not in text


def test_shadow_swallows_errors_and_timeouts_without_leaking_exception_text(monkeypatch, caplog):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-token")
    caplog.set_level(logging.DEBUG, logger=local_shadow.__name__)

    async def boom(payload, *, model, timeout):
        raise RuntimeError(f"upstream echoed {SECRET_SENTINEL}")

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", boom)

    async def run():
        t1 = local_shadow.maybe_shadow_choice(
            [{"role": "user", "content": SECRET_SENTINEL}],
            [("A", "a")],
            {"A": 0.9},
        )
        assert t1 is not None
        await t1
        assert local_shadow._inflight == 0

        async def slow(payload, *, model, timeout):
            await asyncio.sleep(1.0)
            return _logprob_body([("Y", -0.1)])

        monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", slow)
        t2 = local_shadow.maybe_shadow_predicate("rules", SECRET_SENTINEL, 0.7, timeout_s=0.05)
        assert t2 is not None
        await t2
        assert local_shadow._inflight == 0

    asyncio.run(run())
    assert "error=RuntimeError" in caplog.text
    assert "error=TimeoutError" in caplog.text
    assert SECRET_SENTINEL not in caplog.text


def test_shadow_concurrency_cap_skips_when_saturated(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-token")
    monkeypatch.setenv(local_shadow.ENV_MAX_INFLIGHT, "1")
    started = asyncio.Event()
    release = asyncio.Event()
    calls = 0

    async def slow_call(payload, *, model, timeout):
        nonlocal calls
        calls += 1
        started.set()
        await release.wait()
        return _logprob_body([("Y", -0.1), ("N", -2.0)])

    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", slow_call)

    async def run():
        t1 = local_shadow.maybe_shadow_predicate("rules", "q1", 0.8)
        assert t1 is not None
        await started.wait()
        # Saturated: second call must skip cleanly without spawning a task or HTTP call.
        t2 = local_shadow.maybe_shadow_predicate("rules", "q2", 0.2)
        assert t2 is None
        release.set()
        await t1
        assert local_shadow._inflight == 0
        # After release, capacity is available again.
        t3 = local_shadow.maybe_shadow_predicate("rules", "q3", 0.9)
        assert t3 is not None
        await t3

    asyncio.run(run())
    assert calls == 2


def test_decision_hooks_preserve_exact_luna_return_values(monkeypatch):
    monkeypatch.setenv(local_shadow.ENV_ENABLED, "true")
    monkeypatch.setenv(local_shadow.ENV_LOCAL_API_KEY, "fake-token")
    monkeypatch.setattr(llm_router, "decision_choice_enabled", lambda: True)

    expected_dist = {"A": 0.72, "B": 0.28}
    expected_p = 0.37
    seen_hooks = []

    async def fake_luna_choice(messages, choices, *, name, timeout):
        return dict(expected_dist)

    async def fake_luna_pred(rules, text, *, name, timeout):
        return expected_p

    async def failing_shadow(payload, *, model, timeout):
        seen_hooks.append(payload["top_logprobs"])
        raise RuntimeError(f"boom {SECRET_SENTINEL}")

    monkeypatch.setattr(llm_router, "call_decision_choice", fake_luna_choice)
    monkeypatch.setattr(llm_router, "call_decision_predicate", fake_luna_pred)
    monkeypatch.setattr(llm_router, "call_local_shadow_logprobs", failing_shadow)

    matcher = dec.DecisionMatcher()
    opts = [
        {"intent_code": "ORDER_LIST", "intent_name": "订单列表"},
        {"intent_code": "ORDER_STATUS", "intent_name": "订单状态"},
    ]

    async def run():
        got_dist = await matcher._choose_native(
            [{"role": "user", "content": SECRET_SENTINEL}],
            "AB",
            opts,
        )
        assert got_dist == expected_dist
        await asyncio.gather(*list(local_shadow._bg_tasks))

        got_p = await matcher.ask_probability(SECRET_SENTINEL, "operator")
        assert got_p == expected_p
        await asyncio.gather(*list(local_shadow._bg_tasks))

    asyncio.run(run())
    assert seen_hooks == [2, 10]


def test_call_local_shadow_logprobs_uses_isolated_cb_and_verified_pair(monkeypatch):
    # Unverified local model is rejected before any HTTP call.
    with pytest.raises(ValueError, match="unverified local logprob pair"):
        asyncio.run(llm_router.call_local_shadow_logprobs({"messages": []}, model="qwen3:8b"))

    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "fake-token")
    monkeypatch.setattr(llm_router, "_LOCAL_PAIR", QWEN4_LOCAL)
    monkeypatch.setattr("common.ai_level_context.configured_chain", lambda slot: [("aliyun_b_vl", "qwen4-max")])
    monkeypatch.setattr(llm_router, "_log_cache_and_record_budget", lambda *a, **k: None)
    llm_router._CB_FAILURES.pop("local_canada/qwen4:35b-a3b/shadow", None)
    llm_router._CB_FAILURES.pop("local_canada/qwen4:35b-a3b", None)

    sent = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            sent.append((url, json))
            resp = mock.MagicMock(status_code=200, text="{}")
            resp.json = mock.MagicMock(return_value=_logprob_body([("A", -0.05)]))
            return resp

    monkeypatch.setattr(llm_router, "get_llm_http_client", lambda: _Client())
    body = asyncio.run(
        llm_router.call_local_shadow_logprobs(
            {"messages": [{"role": "user", "content": "hi"}], "max_tokens": 1, "logprobs": True, "top_logprobs": 5},
            model="qwen4:35b-a3b",
            timeout=1.5,
        )
    )
    assert body["choices"][0]["logprobs"]["content"][0]["token"] == "A"
    assert len(sent) == 1
    assert sent[0][1]["model"] == "qwen4:35b-a3b"
    assert sent[0][1]["logprobs"] is True
    assert sent[0][1]["top_logprobs"] == 5
