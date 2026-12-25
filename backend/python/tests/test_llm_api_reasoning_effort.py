"""Tests for reasoning_effort passthrough and automatic report max_tokens calibration."""
from llm.api.endpoints import LLMRequest, _build_payload


def test_reasoning_effort_passthrough_and_invalid_ignored():
    req = LLMRequest(messages=[{"role": "user", "content": "hi"}], reasoning_effort="LOW")
    payload = _build_payload(req)
    assert payload["reasoning_effort"] == "low"

    bad = LLMRequest(messages=[{"role": "user", "content": "hi"}], reasoning_effort="extreme")
    bad_payload = _build_payload(bad)
    assert "reasoning_effort" not in bad_payload


def test_automatic_report_enforces_calibrated_max_tokens_floor():
    med = LLMRequest(
        messages=[{"role": "user", "content": "report"}],
        automatic_report=True,
        reasoning_effort="medium",
        max_tokens=1024,
    )
    assert _build_payload(med)["max_tokens"] == 3072

    low = LLMRequest(
        messages=[{"role": "user", "content": "report"}],
        automatic_report=True,
        reasoning_effort="low",
    )
    assert _build_payload(low)["max_tokens"] == 2048

    keep_higher = LLMRequest(
        messages=[{"role": "user", "content": "report"}],
        automatic_report=True,
        reasoning_effort="medium",
        max_tokens=4096,
    )
    assert _build_payload(keep_higher)["max_tokens"] == 4096

    interactive = LLMRequest(
        messages=[{"role": "user", "content": "chat"}],
        automatic_report=False,
        reasoning_effort="medium",
        max_tokens=512,
    )
    assert _build_payload(interactive)["max_tokens"] == 512
