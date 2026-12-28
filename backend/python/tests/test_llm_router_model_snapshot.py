"""Unit tests for OpenAI dated snapshot alias handling in llm_router._note_served."""
from __future__ import annotations

import logging

import pytest

from common import llm_router


@pytest.mark.parametrize(
    "configured,reported",
    [
        ("gpt-5.4-nano", "gpt-5.4-nano"),
        ("gpt-5.4-nano", "gpt-5.4-nano-2026-03-17"),
        ("gpt-5.4-nano", " GPT-5.4-NANO-2026-03-17 "),
        ("gpt-5.4-nano", "gpt-5.4-nano-2026-03-17:latest"),
        ("qwen3.5:27b:latest", "qwen3.5:27b-2026-03-17"),
        ("gpt-5.4-nano", ""),
        ("gpt-5.4-nano", None),
    ],
)
def test_note_served_accepts_exact_and_dated_snapshot(caplog, configured, reported):
    holder = llm_router.begin_served_capture()
    with caplog.at_level(logging.INFO, logger=llm_router.logger.name):
        ok = llm_router._note_served("openai", configured, reported)

    assert ok is True
    assert holder["served_by"] == f"openai/{configured}"
    assert "model mismatch" not in caplog.text


@pytest.mark.parametrize(
    "configured,reported",
    [
        ("gpt-5.4-nano", "gpt-4.1-mini"),
        ("gpt-5.4-nano", "gpt-5.4-nano-mini"),
        ("gpt-5.4-nano", "gpt-5.4-nano-2026-03-17-preview"),
        ("gpt-5.4-nano", "gpt-5.4-nano-20260317"),
        ("gpt-5.4-nano", "gpt-5.4-nano-2026-3-7"),
        ("gpt-5.4-nano", "gpt-5.4-mini-2026-03-17"),
    ],
)
def test_note_served_warns_and_strips_served_by_on_real_mismatch(caplog, configured, reported):
    holder = llm_router.begin_served_capture()
    holder["served_by"] = f"openai/{configured}"
    holder["student_final"] = "1"
    with caplog.at_level(logging.WARNING, logger=llm_router.logger.name):
        ok = llm_router._note_served("openai", configured, reported)

    assert ok is False
    assert "served_by" not in holder
    assert "student_final" not in holder
    assert "model mismatch" in caplog.text
    assert f"configured={configured}" in caplog.text
