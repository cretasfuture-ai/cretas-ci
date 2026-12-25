"""Unit tests for local canada-mini qwen4:35b-a3b registration & LLM_LOCAL_CANADA_MODEL."""
import importlib.util

import pytest

from common import llm_router
from smartbi.services import alert_local_ai

pytestmark = pytest.mark.usefixtures("aliyun_enabled_offline", "egress_as_factory_request")

QWEN4_LOCAL = ("local_canada", "qwen4:35b-a3b")
QWEN3_8B = ("local_canada", "qwen3:8b")


def _load_router(name: str):
    """Load an isolated llm_router module instance under current env vars."""
    spec = importlib.util.spec_from_file_location(name, llm_router.__file__)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_qwen4_local_canada_registered_and_allowed():
    assert QWEN4_LOCAL in llm_router._SAFE_MODELS
    assert llm_router._SAFE_MODELS[QWEN4_LOCAL] is None
    assert QWEN4_LOCAL in llm_router._MINIMAL_SAFE_SET
    assert llm_router._refuse_reason(*QWEN4_LOCAL) is None
    # Unregistered local model remains refused
    assert llm_router._refuse_reason("local_canada", "unregistered-local-model") == "not_allowlisted"


def test_default_local_pair_remains_qwen3_8b(monkeypatch):
    monkeypatch.delenv("LLM_LOCAL_CANADA_MODEL", raising=False)
    monkeypatch.delenv("LLM_LOCAL_27B_MODEL", raising=False)
    router = _load_router("llm_router_qwen4_default_test")
    assert router._LOCAL_PAIR == QWEN3_8B
    assert router._TEXT_TAIL == [QWEN3_8B]
    assert router._ABSOLUTE_LAST == frozenset({QWEN3_8B})


def test_env_switches_local_pair_cleanly_to_qwen4(monkeypatch):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.delenv("LLM_LOCAL_27B_MODEL", raising=False)
    router = _load_router("llm_router_qwen4_switch_test")

    assert router._LOCAL_PAIR == QWEN4_LOCAL
    assert router._TEXT_TAIL == [QWEN4_LOCAL]
    # Lane 9: qwen4:35b-a3b is promoted to local-first and NOT sunk in _ABSOLUTE_LAST.
    assert QWEN4_LOCAL not in router._ABSOLUTE_LAST
    assert router._refuse_reason(*QWEN4_LOCAL) is None

    for slot in router.SLOT:
        chain = router._build_chain(slot)
        if slot in (router.SLOT.VL, router.SLOT.WAREHOUSE_VL):
            assert QWEN4_LOCAL not in chain, slot
            continue
        assert len(chain) == len(set(chain)), f"duplicate entry in {slot.value}: {chain}"
        where = 0 if slot in router._LOCAL_FIRST_SLOTS else -1
        assert chain[where] == QWEN4_LOCAL, f"{slot.value}: {chain}"
        assert QWEN3_8B not in chain, f"{slot.value}: stale qwen3:8b leaked: {chain}"


@pytest.mark.parametrize("cloud_on", [True, False])
def test_no_duplicates_when_local_27b_and_canada_both_qwen4(monkeypatch, cloud_on):
    monkeypatch.setenv("LLM_LOCAL_CANADA_MODEL", "qwen4:35b-a3b")
    monkeypatch.setenv("LLM_LOCAL_27B_MODEL", "qwen4:35b-a3b")
    if cloud_on:
        monkeypatch.setenv("LLM_ALIYUN_ENABLED", "1")
    else:
        monkeypatch.delenv("LLM_ALIYUN_ENABLED", raising=False)
    router = _load_router(f"llm_router_qwen4_dedup_{cloud_on}_test")

    assert router._LOCAL_PAIR == QWEN4_LOCAL
    assert router._LOCAL_27B_PAIR == QWEN4_LOCAL
    assert router._Q1_LOCAL_27B == []

    for slot in router.SLOT:
        chain = router._build_chain(slot)
        assert len(chain) == len(set(chain)), f"duplicate entry in {slot.value} (cloud={cloud_on}): {chain}"


def test_no_duplicates_when_only_local_27b_is_qwen4(monkeypatch):
    monkeypatch.delenv("LLM_LOCAL_CANADA_MODEL", raising=False)
    monkeypatch.setenv("LLM_LOCAL_27B_MODEL", "qwen4:35b-a3b")
    router = _load_router("llm_router_qwen4_27b_only_test")

    assert router._LOCAL_PAIR == QWEN3_8B
    assert router._LOCAL_27B_PAIR == QWEN4_LOCAL
    assert router._Q1_LOCAL_27B == [QWEN4_LOCAL]

    for slot in (router.SLOT.CHAT, router.SLOT.INSIGHTS):
        chain = router._build_chain(slot)
        assert len(chain) == len(set(chain)), f"duplicate entry in {slot.value}: {chain}"
        # Lane 9: _LOCAL_PAIR leads local-first slots, _Q1_LOCAL_27B remains at the tail.
        assert chain[0] == QWEN3_8B and chain[-1] == QWEN4_LOCAL, f"{slot.value}: {chain}"


def test_alert_local_ai_models_contains_qwen4(monkeypatch):
    assert "qwen4:35b-a3b" in alert_local_ai.MODELS
    monkeypatch.setenv("SMARTBI_ALERT_AI_TRANSPORT", "ssh")
    monkeypatch.setenv("SMARTBI_ALERT_AI_MODEL", "qwen4:35b-a3b")
    cfg = alert_local_ai.provider_config()
    assert cfg["model"] == "qwen4:35b-a3b"
    # Existing default unchanged
    monkeypatch.delenv("SMARTBI_ALERT_AI_MODEL", raising=False)
    assert alert_local_ai.provider_config()["model"] == "qwen3.8:27b"
