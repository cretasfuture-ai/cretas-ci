"""Tests for opt-in Tier-2 local Aurora fallback (local_canada -> local_aurora_27b -> openai)."""
from __future__ import annotations

import asyncio
import datetime
import importlib.util
import json
import math

import httpx
import pytest

from common import llm_router as r
from common.llm_router import SLOT

pytestmark = pytest.mark.usefixtures("egress_as_factory_request")

CANADA_QWEN4 = ("local_canada", "qwen4:35b-a3b")
AURORA_GEMMA4 = ("local_aurora_27b", "gemma4-26b-a4b-iq3s:latest")
OPENAI_LOGPROB = ("openai", "gpt-4.1-mini")
AURORA_URL = "http://127.0.0.1:11441/v1"
CANADA_URL = "http://127.0.0.1:11437/v1"

LOCAL_FIRST_SEVEN = (
    SLOT.DECISION,
    SLOT.CHAT,
    SLOT.INSIGHTS,
    SLOT.CHART,
    SLOT.MAPPER,
    SLOT.EXTRACTION,
    SLOT.SIMPLE_TEXT,
)
EXPECTED_OPENAI = {
    SLOT.DECISION: ("openai", "gpt-5.4-mini"),
    SLOT.CHAT: ("openai", "gpt-5.4-nano"),
    SLOT.INSIGHTS: ("openai", "gpt-5.4-mini"),
    SLOT.CHART: ("openai", "gpt-5.4-mini"),
    SLOT.MAPPER: ("openai", "gpt-5.4-mini"),
    SLOT.EXTRACTION: ("openai", "gpt-5.4-nano"),
    SLOT.SIMPLE_TEXT: ("openai", "gpt-5.4-nano"),
    SLOT.REVIEW: ("openai", "gpt-5.4-mini"),
}


def _configure_env(monkeypatch, *, flag: str = "1", cloud: bool = False):
    monkeypatch.setenv("LLM_LOCAL_AURORA_FALLBACK_ENABLED", flag)
    monkeypatch.setenv("LLM_LOCAL_CANADA_BASE_URL", CANADA_URL)
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "canada-test")
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_BASE_URL", AURORA_URL)
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_MODEL", AURORA_GEMMA4[1])
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_API_KEY", "aurora-test")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11439")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "openai-test")
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.delenv("LLM_ANTHROPIC_API_KEY", raising=False)
    monkeypatch.delenv("HTTP_PROXY", raising=False)
    monkeypatch.delenv("ALL_PROXY", raising=False)
    monkeypatch.setenv("LLM_ALIYUN_ENABLED", "1" if cloud else "0")
    monkeypatch.setenv("LLM_ALIYUN_DECISION_ENABLED", "1" if cloud else "0")
    monkeypatch.setattr(r, "_LOCAL_PAIR", CANADA_QWEN4)
    monkeypatch.setattr(r, "_Q1_LOCAL_27B", [])
    monkeypatch.setattr(r, "_today", lambda: datetime.date(2026, 12, 27))
    monkeypatch.setattr(r, "_local_inflight", {})
    monkeypatch.setattr(r, "_aurora_first", {})
    monkeypatch.setattr(r, "_EMPTY_KEY_WARNED", set())
    monkeypatch.setattr(r, "_log_cache_and_record_budget", lambda *a, **k: None)
    for d in (r._CB_FAILURES, r._CB_LAST_FAIL, r._QUOTA_EXHAUSTED_UNTIL):
        d.clear()


def _text_resp(url: str, text: str) -> httpx.Response:
    return httpx.Response(
        200,
        json={"choices": [{"message": {"content": text}}], "usage": {"prompt_tokens": 5, "completion_tokens": 3}},
        request=httpx.Request("POST", url),
    )


def _logprob_resp(url: str, letter: str = "A") -> httpx.Response:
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
                                    {"token": letter, "logprob": math.log(0.95)},
                                    {"token": "B", "logprob": math.log(0.05)},
                                ],
                            }
                        ]
                    },
                }
            ],
            "usage": {"prompt_tokens": 5, "completion_tokens": 1},
        },
        request=httpx.Request("POST", url),
    )


def _load_router(monkeypatch, name: str, *, flag: str = "1", cloud: bool = False):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", CANADA_QWEN4[1])
    _configure_env(monkeypatch, flag=flag, cloud=cloud)
    spec = importlib.util.spec_from_file_location(name, r.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    monkeypatch.setattr(mod, "_today", lambda: datetime.date(2026, 12, 27))
    return mod


def test_default_flag_zero_keeps_existing_chains_unchanged(monkeypatch):
    mod = _load_router(monkeypatch, "llm_router_aurora_fb_flag0", flag="0", cloud=False)
    monkeypatch.delenv("LLM_LOCAL_AURORA_FALLBACK_ENABLED", raising=False)
    assert mod._aurora_fallback_enabled() is False
    assert mod._aurora_pair() is None
    assert mod._action_logprob_chain() == [CANADA_QWEN4, OPENAI_LOGPROB]
    for slot_orig in LOCAL_FIRST_SEVEN + (SLOT.REVIEW,):
        slot = mod.SLOT(slot_orig.value)
        chain = mod._build_chain(slot)
        assert AURORA_GEMMA4 not in chain, f"{slot.value}: {chain}"
        assert chain[0] == CANADA_QWEN4, f"{slot.value}: {chain}"
        assert chain[1] == EXPECTED_OPENAI[slot_orig], f"{slot.value}: {chain}"


@pytest.mark.parametrize("truthy", ["1", "true", "YES", " on "])
def test_flag_env_read_dynamically_for_truthy_values(monkeypatch, truthy):
    _configure_env(monkeypatch, flag=truthy, cloud=False)
    assert r._aurora_fallback_enabled() is True
    assert r._aurora_pair() == AURORA_GEMMA4


@pytest.mark.parametrize("model", [
    "gemma4-26b-a4b-iq3s:latest",
    "qwen4:35b-a3b",
    "my-model-26b",
    "qwen3.8:27b",
    "custom-35b-instruct",
])
def test_aurora_pair_accepts_allowed_model_families_when_flag_on(monkeypatch, model):
    _configure_env(monkeypatch, flag="1", cloud=False)
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_MODEL", model)
    assert r._aurora_pair() == ("local_aurora_27b", model)


@pytest.mark.parametrize("model", ["qwen3:8b", "llama3:7b", ""])
def test_aurora_pair_rejects_unrecognized_model_names(monkeypatch, model):
    _configure_env(monkeypatch, flag="1", cloud=False)
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_MODEL", model)
    assert r._aurora_pair() is None


@pytest.mark.parametrize("cloud", [False, True])
def test_three_tier_chain_across_all_local_first_slots_and_action_logprobs(monkeypatch, cloud):
    mod = _load_router(monkeypatch, f"llm_router_aurora_fb_cloud_{cloud}", flag="1", cloud=cloud)
    for slot_orig in LOCAL_FIRST_SEVEN:
        slot = mod.SLOT(slot_orig.value)
        chain = mod._build_chain(slot)
        expected = (OPENAI_LOGPROB if cloud and slot_orig in (SLOT.DECISION, SLOT.CHART, SLOT.MAPPER)
                    else EXPECTED_OPENAI[slot_orig])
        assert chain[:3] == [CANADA_QWEN4, AURORA_GEMMA4, expected], f"{slot.value} cloud={cloud}: {chain}"
        assert mod._slot_refuse_reason(slot, *AURORA_GEMMA4) is None

    # REVIEW is also allowed and gets Aurora right after local_canada.
    review_slot = mod.SLOT.REVIEW
    review_chain = mod._build_chain(review_slot)
    assert mod._slot_refuse_reason(review_slot, *AURORA_GEMMA4) is None
    if not cloud:
        assert review_chain[:3] == [CANADA_QWEN4, AURORA_GEMMA4, EXPECTED_OPENAI[SLOT.REVIEW]]
    else:
        idx = review_chain.index(CANADA_QWEN4)
        assert review_chain[idx + 1] == AURORA_GEMMA4

    # Vision slots stay isolated from Aurora.
    for vl_slot in (mod.SLOT.VL, mod.SLOT.WAREHOUSE_VL):
        assert AURORA_GEMMA4 not in mod._build_chain(vl_slot)
        assert mod._slot_refuse_reason(vl_slot, *AURORA_GEMMA4) == "provider_disabled"

    # _action_logprob_chain does not require static _LOGPROB_VERIFIED membership for Aurora.
    assert AURORA_GEMMA4 not in mod._LOGPROB_VERIFIED
    assert mod._action_logprob_chain() == [CANADA_QWEN4, AURORA_GEMMA4, OPENAI_LOGPROB]


def test_request_chain_never_rotates_aurora_ahead_of_canada(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=False)
    for slot in (SLOT.CHAT, SLOT.INSIGHTS):
        for _ in range(4):
            chain = r._request_chain(slot, None)
            assert chain[:3] == [CANADA_QWEN4, AURORA_GEMMA4, EXPECTED_OPENAI[slot]]


def test_quiet_hours_and_busy_f006_lease_bypassed_when_flag_on(monkeypatch):
    mod = _load_router(monkeypatch, "llm_router_aurora_fb_247", flag="1", cloud=False)
    monkeypatch.setattr(mod, "_aurora_quiet_hours", lambda now=None: True)
    monkeypatch.setattr(mod, "_f006_lease_is_idle", lambda: False)

    for slot_orig in LOCAL_FIRST_SEVEN + (SLOT.REVIEW,):
        slot = mod.SLOT(slot_orig.value)
        assert mod._slot_refuse_reason(slot, *AURORA_GEMMA4) is None
        chain = mod._build_chain(slot)
        assert chain[:3] == [CANADA_QWEN4, AURORA_GEMMA4, EXPECTED_OPENAI[slot_orig]]

    assert mod._local_try_acquire(AURORA_GEMMA4) is True
    mod._local_release(AURORA_GEMMA4)

    calls = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            calls.append((str(url), json))
            if str(url).startswith(CANADA_URL):
                return httpx.Response(500, text="canada down", request=httpx.Request("POST", url))
            return _text_resp(str(url), "aurora 24/7 reply")

    monkeypatch.setattr(mod, "_client_for", lambda acct: _Client())
    body = asyncio.run(mod.call_chain(mod.SLOT.CHAT, {"messages": [{"role": "user", "content": "hi"}]}))
    assert body["choices"][0]["message"]["content"] == "aurora 24/7 reply"
    assert [u for u, _ in calls] == [CANADA_URL + "/chat/completions", AURORA_URL + "/chat/completions"]


def test_aurora_serves_non_thinking_payload_when_canada_fails_or_cb_open(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=False)
    requests = []

    class _DirectClient:
        async def post(self, url, headers=None, json=None, timeout=None):
            requests.append((str(url), json))
            if str(url).startswith(CANADA_URL):
                raise httpx.ConnectError("canada offline")
            return _text_resp(str(url), "aurora ok")

    class _ProxiedClient:
        async def post(self, *a, **k):
            raise AssertionError("Aurora loopback 11441 must never use the SOCKS5 egress proxy client")

    monkeypatch.setattr(r, "get_llm_http_client", lambda: _DirectClient())
    monkeypatch.setattr(r, "get_llm_proxied_http_client", lambda: _ProxiedClient())

    # First call: Canada fails -> Aurora serves with chat_template_kwargs.enable_thinking = False.
    resp1 = asyncio.run(r.call_chain(SLOT.CHAT, {"messages": [{"role": "user", "content": "ping"}]}))
    assert resp1["choices"][0]["message"]["content"] == "aurora ok"
    assert [u for u, _ in requests] == [CANADA_URL + "/chat/completions", AURORA_URL + "/chat/completions"]
    aurora_payload = requests[1][1]
    assert aurora_payload["model"] == AURORA_GEMMA4[1]
    assert aurora_payload["chat_template_kwargs"] == {"enable_thinking": False}
    assert "enable_thinking" not in aurora_payload
    assert "extra_body" not in aurora_payload

    # Force Canada circuit open -> second call skips Canada and goes straight to Aurora.
    r._CB_FAILURES[f"{CANADA_QWEN4[0]}/{CANADA_QWEN4[1]}"] = 10
    r._CB_LAST_FAIL[f"{CANADA_QWEN4[0]}/{CANADA_QWEN4[1]}"] = r.time.time()
    requests.clear()
    resp2 = asyncio.run(r.call_chain(SLOT.CHAT, {"messages": [{"role": "user", "content": "ping2"}]}))
    assert resp2["choices"][0]["message"]["content"] == "aurora ok"
    assert [u for u, _ in requests] == [AURORA_URL + "/chat/completions"]
    assert requests[0][1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_action_logprob_call_chain_uses_aurora_tier2_with_non_thinking_payload(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=True)
    requests = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            requests.append((str(url), json))
            if str(url).startswith(CANADA_URL):
                return httpx.Response(503, text="down", request=httpx.Request("POST", url))
            return _logprob_resp(str(url), "A")

    monkeypatch.setattr(r, "_client_for", lambda acct: _Client())
    token = r._ACTION_LOGPROB_CONTEXT.set(True)
    try:
        body = asyncio.run(
            r.call_chain(
                SLOT.DECISION,
                {"messages": [{"role": "user", "content": "choose"}], "max_tokens": 1, "logprobs": True, "top_logprobs": 2},
                free_decision_logprobs_only=True,
            )
        )
    finally:
        r._ACTION_LOGPROB_CONTEXT.reset(token)

    assert body["choices"][0]["logprobs"]["content"][0]["token"] == "A"
    assert [u for u, _ in requests] == [CANADA_URL + "/chat/completions", AURORA_URL + "/chat/completions"]
    assert requests[1][1]["chat_template_kwargs"] == {"enable_thinking": False}


def test_aurora_failure_falls_through_to_openai(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=False)
    calls = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            calls.append((str(url), json["model"]))
            if str(url).startswith(CANADA_URL):
                return httpx.Response(500, text="canada err", request=httpx.Request("POST", url))
            if str(url).startswith(AURORA_URL):
                return httpx.Response(500, text="aurora err", request=httpx.Request("POST", url))
            return _text_resp(str(url), "openai tier3 ok")

    monkeypatch.setattr(r, "_client_for", lambda acct: _Client())
    body = asyncio.run(r.call_chain(SLOT.CHAT, {"messages": [{"role": "user", "content": "hi"}]}))
    assert body["choices"][0]["message"]["content"] == "openai tier3 ok"
    assert calls == [
        (CANADA_URL + "/chat/completions", CANADA_QWEN4[1]),
        (AURORA_URL + "/chat/completions", AURORA_GEMMA4[1]),
        ("https://api.openai.com/v1/chat/completions", "gpt-5.4-nano"),
    ]


def test_aurora_inflight_limit_one_falls_through_immediately_to_openai(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=False)
    monkeypatch.setattr(r, "_AURORA_MAX_INFLIGHT", 1)
    assert r._local_try_acquire(AURORA_GEMMA4) is True
    calls = []

    class _Client:
        async def post(self, url, headers=None, json=None, timeout=None):
            calls.append((str(url), json["model"]))
            if str(url).startswith(CANADA_URL):
                return httpx.Response(500, text="canada err", request=httpx.Request("POST", url))
            if str(url).startswith(AURORA_URL):
                raise AssertionError("Aurora must not be called when inflight limit (1) is saturated")
            return _text_resp(str(url), "openai immediate fallback")

    monkeypatch.setattr(r, "_client_for", lambda acct: _Client())
    try:
        started = r.time.monotonic()
        body = asyncio.run(r.call_chain(SLOT.CHAT, {"messages": [{"role": "user", "content": "hi"}]}))
        elapsed = r.time.monotonic() - started
    finally:
        r._local_release(AURORA_GEMMA4)

    assert body["choices"][0]["message"]["content"] == "openai immediate fallback"
    assert calls == [
        (CANADA_URL + "/chat/completions", CANADA_QWEN4[1]),
        ("https://api.openai.com/v1/chat/completions", "gpt-5.4-nano"),
    ]
    assert elapsed < 1.0, f"Expected immediate fallthrough without queueing, took {elapsed:.2f}s"
    assert r._CB_FAILURES.get(f"{AURORA_GEMMA4[0]}/{AURORA_GEMMA4[1]}", 0) == 0


def test_direct_route_check_respects_no_proxy_for_11441(monkeypatch):
    _configure_env(monkeypatch, flag="1", cloud=False)
    assert r._aurora_chart_direct_route() is True
    assert r._provider_config("local_aurora_27b") == (AURORA_URL, "aurora-test")

    # Even with HTTP_PROXY set, NO_PROXY=127.0.0.1 permits direct loopback route.
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:11439")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    assert r._aurora_chart_direct_route() is True
    assert r._provider_config("local_aurora_27b") == (AURORA_URL, "aurora-test")

    # Without 127.0.0.1 in NO_PROXY, loopback bearer request is blocked.
    monkeypatch.setenv("NO_PROXY", "localhost")
    assert r._aurora_chart_direct_route() is False
    assert r._provider_config("local_aurora_27b") == ("", "")
