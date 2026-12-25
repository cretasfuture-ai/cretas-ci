"""Opt-in, non-blocking shadow A/B comparator: local_canada/qwen4:35b-a3b vs Luna.

Privacy invariant (B615): log ONLY bounded identifiers and numeric readings.
Never log raw user query text, conversation history, role names, customer names,
exception messages, or bearer tokens.
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
from typing import Any, Dict, List, Mapping, Optional, Sequence, Set, Tuple

logger = logging.getLogger(__name__)

ENV_ENABLED = "AI_DECISION_LOCAL_SHADOW_ENABLED"
ENV_FACTORIES = "AI_DECISION_LOCAL_SHADOW_FACTORIES"
ENV_MODEL = "AI_DECISION_LOCAL_SHADOW_MODEL"
ENV_TIMEOUT_S = "AI_DECISION_LOCAL_SHADOW_TIMEOUT_S"
ENV_MAX_INFLIGHT = "AI_DECISION_LOCAL_SHADOW_MAX_INFLIGHT"
ENV_LOCAL_API_KEY = "LLM_LOCAL_CANADA_API_KEY"

DEFAULT_MODEL = "qwen4:35b-a3b"
DEFAULT_TIMEOUT_S = 2.0
MAX_TIMEOUT_S = 5.0
DEFAULT_MAX_INFLIGHT = 1

_TRUTHY = frozenset({"1", "true", "yes", "on"})
_inflight = 0
_bg_tasks: Set[asyncio.Task] = set()


def _is_enabled() -> bool:
    return (os.getenv(ENV_ENABLED) or "").strip().lower() in _TRUTHY


def _has_local_key() -> bool:
    return bool((os.getenv(ENV_LOCAL_API_KEY) or "").strip())


def _model_name() -> str:
    return (os.getenv(ENV_MODEL) or "").strip() or DEFAULT_MODEL


def _timeout_s(override: Optional[float] = None) -> float:
    if override is not None:
        return min(max(0.05, float(override)), MAX_TIMEOUT_S)
    raw = (os.getenv(ENV_TIMEOUT_S) or "").strip()
    if not raw:
        return DEFAULT_TIMEOUT_S
    try:
        value = float(raw)
    except ValueError:
        return DEFAULT_TIMEOUT_S
    if not math.isfinite(value) or value <= 0:
        return DEFAULT_TIMEOUT_S
    return min(value, MAX_TIMEOUT_S)


def _max_inflight() -> int:
    raw = (os.getenv(ENV_MAX_INFLIGHT) or "").strip()
    if not raw:
        return DEFAULT_MAX_INFLIGHT
    try:
        return max(1, int(raw))
    except ValueError:
        return DEFAULT_MAX_INFLIGHT


def _factory_allowed() -> bool:
    raw = (os.getenv(ENV_FACTORIES) or "").strip()
    if not raw:
        return True
    allowed = {part.strip() for part in raw.split(",") if part.strip()}
    if not allowed:
        return True
    from common.llm_client import _egress_factory

    factory_id = _egress_factory()
    return bool(factory_id and factory_id in allowed)


def _can_dispatch() -> bool:
    if not _is_enabled() or not _has_local_key():
        return False
    if _inflight >= _max_inflight():
        return False
    return _factory_allowed()


def _extract_token_probs(body: Any, valid_tokens: Set[str]) -> Optional[Dict[str, float]]:
    """Aggregate normalized probabilities for `valid_tokens` from first-token top_logprobs."""
    try:
        ch = (body.get("choices") or [{}])[0]
        content = ((ch.get("logprobs") or {}).get("content")) or []
        top = (content[0].get("top_logprobs") or []) if content else []
    except Exception:  # noqa: BLE001
        return None
    agg: Dict[str, float] = {}
    for entry in top:
        if not isinstance(entry, Mapping):
            continue
        tok = str(entry.get("token", "")).strip().upper()
        if tok in valid_tokens:
            try:
                lp = float(entry["logprob"])
            except (KeyError, TypeError, ValueError):
                continue
            if math.isfinite(lp):
                agg[tok] = agg.get(tok, 0.0) + math.exp(lp)
    total = sum(agg.values())
    if not agg or not math.isfinite(total) or total <= 0:
        return None
    return {tok: prob / total for tok, prob in agg.items()}


def _top_entry(probs: Mapping[str, float], valid_tokens: Set[str]) -> Tuple[str, float]:
    best_tok = "NONE"
    best_p = -1.0
    for tok, prob in probs.items():
        key = str(tok).strip().upper()
        if key not in valid_tokens or isinstance(prob, bool):
            continue
        try:
            val = float(prob)
        except (TypeError, ValueError):
            continue
        if math.isfinite(val) and val > best_p:
            best_tok = key
            best_p = val
    if best_tok == "NONE":
        return "NONE", 0.0
    return best_tok, max(0.0, min(1.0, best_p))


def _log_comparison(
    kind: str,
    agree: bool,
    luna_top: str,
    local_top: str,
    luna_p: float,
    local_p: float,
    elapsed_ms: int,
) -> None:
    logger.info(
        "local_shadow kind=%s agree=%s luna_top=%s local_top=%s luna_p=%.3f local_p=%.3f ms=%d",
        kind,
        str(agree).lower(),
        luna_top,
        local_top,
        luna_p,
        local_p,
        elapsed_ms,
    )


def _schedule(coro_factory) -> Optional[asyncio.Task]:
    global _inflight
    try:
        loop = asyncio.get_running_loop()
    except RuntimeError:
        return None
    _inflight += 1

    async def _runner() -> None:
        global _inflight
        try:
            await coro_factory()
        except asyncio.CancelledError:
            raise
        except Exception as ex:  # noqa: BLE001
            # Never log exception message text — only the class name.
            logger.debug("local_shadow error=%s", type(ex).__name__)
        finally:
            _inflight = max(0, _inflight - 1)

    task = loop.create_task(_runner())
    _bg_tasks.add(task)
    task.add_done_callback(_bg_tasks.discard)
    return task


async def _run_shadow_choice(
    messages: List[Dict[str, Any]],
    valid_letters: Set[str],
    luna_top: str,
    luna_p: float,
    model: str,
    timeout: float,
) -> None:
    from common.llm_metrics import llm_caller_context
    from common.llm_redactor import utterance_egress
    from common.llm_router import call_local_shadow_logprobs

    payload = {
        "messages": messages,
        "max_tokens": 1,
        "logprobs": True,
        "top_logprobs": min(20, max(1, len(valid_letters))),
    }
    started = time.monotonic()
    try:
        with llm_caller_context("ai_decision"), utterance_egress():
            body = await asyncio.wait_for(
                call_local_shadow_logprobs(payload, model=model, timeout=timeout),
                timeout=timeout,
            )
    except Exception as ex:  # noqa: BLE001
        elapsed_ms = int((time.monotonic() - started) * 1000)
        logger.debug("local_shadow kind=choice error=%s ms=%d", type(ex).__name__, elapsed_ms)
        return
    elapsed_ms = int((time.monotonic() - started) * 1000)
    local_probs = _extract_token_probs(body, valid_letters)
    local_top, local_p = _top_entry(local_probs or {}, valid_letters)
    agree = local_top != "NONE" and luna_top == local_top
    _log_comparison("choice", agree, luna_top, local_top, luna_p, local_p, elapsed_ms)


async def _run_shadow_predicate(
    rules: str,
    text: str,
    luna_p: float,
    model: str,
    timeout: float,
) -> None:
    from common.llm_metrics import llm_caller_context
    from common.llm_redactor import utterance_egress
    from common.llm_router import call_local_shadow_logprobs

    messages = [
        {
            "role": "system",
            "content": (
                f"{rules}\n"
                "只输出一个大写字母：Y 表示 true（必须先问），N 表示 false（不用先问）。不要任何其他字符。"
            ),
        },
        {"role": "user", "content": text},
        {"role": "assistant", "content": "答案：", "partial": True},
    ]
    payload = {
        "messages": messages,
        "max_tokens": 1,
        "logprobs": True,
        "top_logprobs": 10,
    }
    started = time.monotonic()
    try:
        with llm_caller_context("ai_decision"), utterance_egress():
            body = await asyncio.wait_for(
                call_local_shadow_logprobs(payload, model=model, timeout=timeout),
                timeout=timeout,
            )
    except Exception as ex:  # noqa: BLE001
        elapsed_ms = int((time.monotonic() - started) * 1000)
        logger.debug("local_shadow kind=predicate error=%s ms=%d", type(ex).__name__, elapsed_ms)
        return
    elapsed_ms = int((time.monotonic() - started) * 1000)
    yn_probs = _extract_token_probs(body, {"Y", "N"})
    luna_top = "Y" if luna_p >= 0.5 else "N"
    if not yn_probs:
        _log_comparison("predicate", False, luna_top, "NONE", luna_p, 0.0, elapsed_ms)
        return
    local_p = max(0.0, min(1.0, yn_probs.get("Y", 0.0)))
    local_top = "Y" if local_p >= 0.5 else "N"
    agree = luna_top == local_top
    _log_comparison("predicate", agree, luna_top, local_top, luna_p, local_p, elapsed_ms)


def maybe_shadow_choice(
    messages: Sequence[Mapping[str, Any]],
    choices: Sequence[Tuple[str, str]],
    luna_probs: Optional[Mapping[str, float]],
    *,
    timeout_s: Optional[float] = None,
) -> Optional[asyncio.Task]:
    """Fire-and-forget shadow A/B for A-T intent fine-selection. Total no-op when disabled."""
    try:
        if not _can_dispatch() or not choices or not isinstance(luna_probs, Mapping):
            return None
        valid_letters = {str(letter).strip().upper() for letter, _ in choices if str(letter).strip()}
        if not valid_letters:
            return None
        luna_top, luna_p = _top_entry(luna_probs, valid_letters)
        if luna_top == "NONE":
            return None
        copied_messages = [dict(m) for m in messages]
        model = _model_name()
        timeout = _timeout_s(timeout_s)
        return _schedule(
            lambda: _run_shadow_choice(copied_messages, valid_letters, luna_top, luna_p, model, timeout)
        )
    except Exception:  # noqa: BLE001
        return None


def maybe_shadow_predicate(
    rules: str,
    text: str,
    luna_p_ask: Any,
    *,
    timeout_s: Optional[float] = None,
) -> Optional[asyncio.Task]:
    """Fire-and-forget shadow A/B for ask_probability (Y/N predicate). Total no-op when disabled."""
    try:
        if not _can_dispatch() or isinstance(luna_p_ask, bool) or not isinstance(luna_p_ask, (int, float)):
            return None
        luna_p = float(luna_p_ask)
        if not math.isfinite(luna_p):
            return None
        luna_p = max(0.0, min(1.0, luna_p))
        model = _model_name()
        timeout = _timeout_s(timeout_s)
        return _schedule(
            lambda: _run_shadow_predicate(str(rules), str(text), luna_p, model, timeout)
        )
    except Exception:  # noqa: BLE001
        return None
