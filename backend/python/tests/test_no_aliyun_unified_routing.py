"""Offline checks of live slot resolution, dispatch, and the daily probe."""
import importlib.util
import os
import subprocess
import sys
from pathlib import Path

import httpx
import pytest

from ai.matcher.decision import DecisionMatcher, local_first_decision_enabled
from aliyun_switch import aliyun_enabled, decision_cloud_enabled
from common import llm_router as router
from common.llm_metrics import _llm_factory
from scripts import probe_llm_registry as probe


QWEN = ("local_canada", "qwen4:35b-a3b")
GEMMA = ("local_aurora_27b", "gemma4-26b-a4b-iq3s:latest")
MINI = ("openai", "gpt-5.4-mini")
NANO = ("openai", "gpt-5.4-nano")


@pytest.fixture(autouse=True)
def defaults(monkeypatch):
    for key in ("LLM_ALIYUN_ENABLED", "LLM_ALIYUN_DECISION_ENABLED", "LLM_LOCAL_CANADA_MODEL",
                "LLM_LOCAL_27B_MODEL", "LLM_LOCAL_AURORA_27B_MODEL", "LLM_ANTHROPIC_API_KEY",
                "LLM_VL_CHAIN", "AI_DECISION_LOCAL_FIRST", "STAGE_DECISION_PROVIDER"):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("LLM_PAID_GENERATIVE", "1")
    monkeypatch.setenv("LLM_EGRESS_PROXY", "socks5h://127.0.0.1:11438")
    monkeypatch.setenv("LLM_OPENAI_API_KEY", "offline")


def load_router():
    # The Canada models and vision configuration are resolved at import time.
    spec = importlib.util.spec_from_file_location("offline_router", router.__file__)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def nodes(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_27B_MODEL", QWEN[1])
    monkeypatch.setenv("LLM_LOCAL_CANADA_API_KEY", "offline")
    monkeypatch.setenv("LLM_LOCAL_AURORA_FALLBACK_ENABLED", "1")
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_MODEL", GEMMA[1])
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_BASE_URL", "http://127.0.0.1:11441/v1")
    monkeypatch.setenv("LLM_LOCAL_AURORA_27B_API_KEY", "offline")
    monkeypatch.setenv("NO_PROXY", "127.0.0.1")
    monkeypatch.setenv("LLM_VL_CHAIN", "/".join(QWEN))
    return load_router()


def test_default_slots_have_a_paid_fallback_without_local_config():
    assert not aliyun_enabled() and not decision_cloud_enabled()
    r = load_router()
    for slot in r.SLOT:
        chain = r.SLOT_MODELS[slot]
        assert chain and chain[-1] in (NANO, MINI), slot
        assert all(a in {"local_canada", "local_aurora_27b", "openai"} for a, _ in chain)
        assert r._slot_refuse_reason(slot, *chain[-1]) is None
        if slot in (r.SLOT.VL, r.SLOT.WAREHOUSE_VL):
            assert chain == [MINI]


def test_all_slots_and_stale_level_routes(nodes):
    r = nodes
    assert local_first_decision_enabled() and r.local_decision_logprobs()
    for slot in r.SLOT:
        paid = NANO if slot in (r.SLOT.CHAT, r.SLOT.EXTRACTION, r.SLOT.SIMPLE_TEXT) else MINI
        expected = [QWEN, MINI] if slot in (r.SLOT.VL, r.SLOT.WAREHOUSE_VL) else [QWEN, GEMMA, paid]
        assert r.SLOT_MODELS[slot] == expected, slot
        assert r._request_chain(slot, [("aliyun_c_vl", "qwen4-max")]) == expected
        assert all(r._slot_refuse_reason(slot, *p) is None for p in expected)


@pytest.mark.parametrize("key,value", [("LLM_PAID_GENERATIVE", None), ("LLM_PAID_GENERATIVE", "0"),
                                      ("LLM_EGRESS_PROXY", ""), ("LLM_OPENAI_API_KEY", " ")])
def test_paid_generation_requires_all_three(nodes, monkeypatch, key, value):
    if value is None:
        monkeypatch.delenv(key)
    else:
        monkeypatch.setenv(key, value)
    for slot in nodes.SLOT:
        assert nodes.SLOT_MODELS[slot][0] == QWEN
        assert all(a.startswith("local_") for a, _ in nodes.SLOT_MODELS[slot])
        assert nodes._configured_candidate_refusal(slot, *MINI) == "paid_generative_disabled"


@pytest.mark.parametrize("generation,decision", [("1", "0"), ("0", "1"), ("1", "1"), ("true", " 1")])
def test_switches_are_independent(nodes, monkeypatch, generation, decision):
    monkeypatch.setenv("LLM_ALIYUN_ENABLED", generation)
    monkeypatch.setenv("LLM_ALIYUN_DECISION_ENABLED", decision)
    assert aliyun_enabled() == (generation == "1")
    assert decision_cloud_enabled() == (decision == "1")
    for slot in (nodes.SLOT.CHAT, nodes.SLOT.DECISION):
        grant = decision if slot == nodes.SLOT.DECISION else generation
        assert any(a.startswith("aliyun") for a, _ in nodes.SLOT_MODELS[slot]) == (grant == "1")


@pytest.mark.asyncio
@pytest.mark.parametrize("slot", list(router.SLOT))
async def test_real_dispatch_skips_failed_nodes(nodes, monkeypatch, egress_as_factory_request, slot):
    r = nodes
    slot = r.SLOT(slot.value)
    calls = []

    class Client:
        def __init__(self, account):
            self.account = account

        async def post(self, url, *, json, **kwargs):
            calls.append((self.account, json["model"]))
            request = httpx.Request("POST", url)
            if self.account != "openai":
                return httpx.Response(503, request=request)
            return httpx.Response(200, request=request, json={"choices": [{"message": {"content": '{"ok":true}'}}]})

    monkeypatch.setattr(r, "_client_for", Client)
    monkeypatch.setattr(r, "_log_cache_and_record_budget", lambda *args: None)
    monkeypatch.setattr(r, "_quota_should_skip", lambda key: False)
    monkeypatch.setattr(r, "_quota_record_success", lambda key: None)
    content = "Return JSON"
    if slot in (r.SLOT.VL, r.SLOT.WAREHOUSE_VL):
        content = [{"type": "image_url", "image_url": {"url": "data:image/png;base64,AA=="}}]
    token = _llm_factory.set("F006")
    try:
        await r.call_chain(slot, {"messages": [{"role": "user", "content": content}]})
    finally:
        _llm_factory.reset(token)
    assert calls == r.SLOT_MODELS[slot]


@pytest.mark.asyncio
async def test_matcher_exhausts_local_scores_before_luna(nodes, monkeypatch, egress_as_factory_request):
    calls = []

    class Unavailable:
        def __init__(self, account):
            self.account = account

        async def post(self, url, *, json, **kwargs):
            calls.append((self.account, json["model"]))
            return httpx.Response(503, request=httpx.Request("POST", url))

    async def luna(messages, choices, **kwargs):
        calls.append(router.DECISION_CHOICE_PAIR)
        return {code: float(index == 0) for index, (code, _) in enumerate(choices)}

    monkeypatch.setattr(router, "_LOCAL_27B_PAIR", QWEN)
    monkeypatch.setattr(router, "_client_for", Unavailable)
    monkeypatch.setattr(router, "_CB_FAILURES", {})
    monkeypatch.setattr(router, "_CB_LAST_FAIL", {})
    monkeypatch.setattr(router, "_quota_should_skip", lambda key: False)
    monkeypatch.setattr(router, "call_decision_choice", luna)
    rows = [{"intent_code": code, "intent_name": code} for code in ("LIST", "COUNT")]
    assert await DecisionMatcher().choose("test", "operator", rows)
    assert calls == [QWEN, GEMMA, ("openai", "gpt-6-luna")]


def test_glm_cannot_override_disabled_decision(nodes, monkeypatch):
    monkeypatch.setenv("AI_DECISION_GLM_ENABLED", "1")
    pair = ("aliyun_c_vl", "glm-5.4")
    assert nodes._glm_accounts() == []
    token = nodes._CHOICE_PAIR.set(pair)
    try:
        assert nodes._request_chain(nodes.SLOT.DECISION, None) == []
        assert nodes._slot_refuse_reason(nodes.SLOT.DECISION, *pair) == "provider_disabled"
    finally:
        nodes._CHOICE_PAIR.reset(token)


@pytest.mark.asyncio
async def test_registry_disabled_before_any_probe(monkeypatch, capsys):
    def forbidden(*args, **kwargs):
        pytest.fail("disabled probes must skip before credentials, quota reservation or HTTP")

    monkeypatch.setattr(probe, "audit_pairs", forbidden)
    monkeypatch.setattr(probe, "_run", forbidden)
    monkeypatch.setattr(router, "_provider_config", forbidden)
    assert probe.main() == probe.main(decision_only=True) == await probe.audit_registry() == 0
    assert capsys.readouterr().out.count("skipped Aliyun") == 3


@pytest.mark.parametrize("args", [[], ["--scheduled"], ["--decision-only"], ["--account", "aliyun_a_vl"]])
def test_registry_cli_skips_with_success(args):
    env = {k: v for k, v in os.environ.items() if k.upper() in {"PATH", "SYSTEMROOT", "WINDIR"}}
    env["AI_DECISION_GLM_ENABLED"] = "1"  # daily cron wrapper
    result = subprocess.run([sys.executable, "-X", "utf8", str(Path(probe.__file__)), *args],
                            capture_output=True, timeout=15, env=env)
    assert result.returncode == 0, result.stderr
    assert b"skipped Aliyun" in result.stdout
