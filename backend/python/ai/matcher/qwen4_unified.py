"""P1 Unified Qwen4 structured intent router with conditional reasoning escalation.

Replaces the legacy multi-hop chain (shortlist + purpose + choose_luna + ask_probability +
fallback_combo) behind the canary flag ``AI_DECISION_UNIFIED=1`` (default OFF).

Design invariants:
  * ZERO hardcoded sentence regex / keyword rules — strictly semantic LLM routing plus
    deterministic JSON schema & catalog membership validation.
  * Fast path runs ``reasoning_effort="none"`` (~450-550ms on canada-mini qwen4:35b-a3b).
  * Conditional escalation runs ``reasoning_effort="low"`` (~700-2500ms) only when needed:
    low/medium confidence, ambiguous read-vs-write, WRITE primary competing against READ
    candidates (prevents B883), degraded rerank, narrow rerank margin, or multi-intent.
  * Returns ``None`` on malformed output / provider failure so orchestrator falls back
    cleanly to the existing decision path.
"""
from __future__ import annotations

import json
import logging
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Mapping, Optional, Sequence, Tuple

from ai.db import _is_write_row
from ai.matcher.decision import history_block, intent_text, role_line

logger = logging.getLogger(__name__)

VALID_PURPOSES = frozenset({
    "CURRENT",
    "CONSULTATION",
    "SOCIAL",
    "INFORMATION_ONLY",
    "WRITE_REQUEST",
    "UNRESOLVED",
})
VALID_RW = frozenset({"READ", "WRITE", "AMBIGUOUS"})
VALID_CONFIDENCE = frozenset({"HIGH", "MEDIUM", "LOW"})

CONFIDENCE_SCORES: Dict[str, float] = {
    "HIGH": 0.90,
    "MEDIUM": 0.78,
    "LOW": 0.55,
}

UNIFIED_SYSTEM_PROMPT = """你是食品加工厂 ERP 与 SmartBI 系统的统一意图路由器。
严格只输出一行紧凑合法 JSON，不要输出任何额外说明或多余字段：
{"purpose":"CURRENT|CONSULTATION|SOCIAL|INFORMATION_ONLY|WRITE_REQUEST|UNRESOLVED","read_or_write":"READ|WRITE|AMBIGUOUS","selected_intents":["CODE1"],"confidence":"HIGH|MEDIUM|LOW","need_clarify":false,"clarify_question":null}
决策准则（基于语义理解）：
1. 严格区分只读查询(READ: 查看/统计/报表/查询/汇总/排名/分析)与写入操作(WRITE: 新建/提交/报工写入/完成/修改/删除/审批)。绝对不要把查询报工产量、查询生产进度误判为写入完成意图。
2. 仅询问操作教程、概念解释、闲聊、或明确表示不要执行时，purpose 设为 CONSULTATION / SOCIAL / INFORMATION_ONLY，selected_intents 设为 []，need_clarify 设为 false。但若用户在追问业务异常原因或做跨维诊断（例如询问为什么逾期增多、是不是产能或库存问题），必须判定为 CURRENT，并在 selected_intents 中选出 2-3 个最相关的只读查询意图以便拉取真实数据作答。
3. 当目标单据/批次/对象无上下文且确实无法消歧（例如仅说"那个超期的单子/那张单子"未指明销售、采购还是生产工单），或读写意图确实两可时，必须设 need_clarify=true，并用与请求语言一致的简洁一句话填写 clarify_question（不要擅自猜一个模块）。
4. 当用户在一句话中明确同时索取 2-3 项彼此独立的只读数据时，可在 selected_intents 中列出最多 3 个 READ 意图码。
5. selected_intents 中的每个意图码必须严格来自下方候选列表，严禁编造列表之外的代码。
6. 若意图非常明确且单一匹配，confidence 设为 HIGH；有一定把握但存在相近候选，设为 MEDIUM；不太确定或依赖追问，设为 LOW。
7. 精准区分相似业务对象：询问采购单进度或未到货采购单优先选采购订单列表/汇总意图而非仓储收货流水；询问客户欠款、资金压在客户处或应收/待开票优先选应收账龄/开票状态意图而非通用客户统计；询问供应商欠款优先选应付意图；询问委外加工/外协发料收货选 OUTSOURCE_TASK_QUERY；询问待下单缺料/采购需求选 PURCHASE_REQUIREMENT_QUERY（区别于已下单采购单）；询问收款单/回款记录/逾期应收单据选 CUSTOMER_RECEIPT_QUERY（区别于客户统计）；询问客户协议价/供应商报价选 PARTNER_PRICE_QUERY。"""

ESCALATION_NOTE = (
    "\n\n【复核提示】请二次仔细核查："
    "① 用户究竟是在读取/查询数据(READ)，还是要求写入/提交/修改业务数据(WRITE)；"
    "② 所选意图是否比其他候选更贴合具体业务对象；"
    "③ 若指代不清或信息缺失导致无法唯一执行，请直接设 need_clarify=true 并给出简洁追问。"
)


READ_MODE_PROMPT_ADDENDUM = (
    "\n【当前工作区：咨询（只读 READ）】"
    "你只能从下方只读候选列表中选择查询/分析意图。"
    "如果用户明确要求执行写入/新建/修改/删除/提交/审批等操作（而不是问操作教程），"
    "必须设 purpose=\"WRITE_REQUEST\"、read_or_write=\"WRITE\"、selected_intents=[]，"
    "并从【可识别写操作列表】中选出最匹配的一项填入 write_intent_code（无精确匹配则填 null），"
    "绝不把写请求硬塞进只读意图。"
)

OPERATE_MODE_PROMPT_ADDENDUM = (
    "\n【当前工作区：操作（执行 OPERATE）】"
    "候选列表已按当前用户的角色和权限过滤。"
    "标注为 W 的是用户有权执行的写操作，标注为 R 的是只读查询。"
    "若用户在下达明确业务操作指令，优先精准匹配对应的 W 意图；"
    "若只是先查信息再决定，可匹配 R 意图；信息不足或目标单据不明确时设 need_clarify=true。"
)

MAX_WRITE_OPTIONS_IN_PROMPT = 40


@dataclass
class ParsedUnifiedDecision:
    purpose: str
    read_or_write: str
    selected_intents: List[str]
    confidence: str
    need_clarify: bool
    clarify_question: Optional[str]
    reason: str
    write_intent_code: Optional[str] = None


@dataclass
class UnifiedDecision:
    parsed: ParsedUnifiedDecision
    escalated: bool
    escalation_reason: str
    fast_ms: int
    escalate_ms: int
    total_ms: int


def _extract_json_object(raw: str) -> Optional[Dict[str, Any]]:
    text = (raw or "").strip()
    if not text:
        return None
    if text.startswith("```"):
        lines = text.splitlines()
        if lines and lines[0].lstrip().startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        parsed = json.loads(text)
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        pass
    start = text.find("{")
    end = text.rfind("}")
    if start < 0 or end <= start:
        return None
    try:
        parsed = json.loads(text[start : end + 1])
        return parsed if isinstance(parsed, dict) else None
    except ValueError:
        return None


def parse_unified_response(
    raw: str,
    valid_codes: Sequence[str] | Mapping[str, Any],
    *,
    max_intents: int = 3,
    write_options: Optional[Mapping[str, str]] = None,
) -> Optional[ParsedUnifiedDecision]:
    """Validate unified JSON response strictly against schema and visible catalog codes."""
    obj = _extract_json_object(raw)
    if obj is None:
        return None
    valid_set = set(valid_codes.keys()) if isinstance(valid_codes, Mapping) else set(valid_codes)

    purpose = str(obj.get("purpose") or "").strip().upper()
    if purpose not in VALID_PURPOSES:
        return None
    rw = str(obj.get("read_or_write") or "AMBIGUOUS").strip().upper()
    if rw not in VALID_RW:
        rw = "AMBIGUOUS"
    confidence = str(obj.get("confidence") or "LOW").strip().upper()
    if confidence not in VALID_CONFIDENCE:
        confidence = "LOW"

    raw_intents = obj.get("selected_intents")
    if raw_intents is None:
        raw_intents = []
    if not isinstance(raw_intents, list):
        return None
    limit = max(1, min(3, int(max_intents)))
    selected: List[str] = []
    for item in raw_intents:
        code = str(item or "").strip()
        if code and code in valid_set and code not in selected:
            selected.append(code)
            if len(selected) >= limit:
                break

    need_clarify = bool(obj.get("need_clarify", False))
    cq_raw = obj.get("clarify_question")
    clarify_question = str(cq_raw).strip() if isinstance(cq_raw, str) and cq_raw.strip() else None
    reason = str(obj.get("reason") or "").strip()[:200]
    write_code: Optional[str] = None
    if purpose == "WRITE_REQUEST" and write_options:
        raw_wc = obj.get("write_intent_code")
        if isinstance(raw_wc, str) and raw_wc.strip() in write_options:
            write_code = raw_wc.strip()

    return ParsedUnifiedDecision(
        purpose=purpose,
        read_or_write=rw,
        selected_intents=selected,
        confidence=confidence,
        need_clarify=need_clarify,
        clarify_question=clarify_question,
        reason=reason,
        write_intent_code=write_code,
    )


def format_candidate_table(candidates: Sequence[Dict[str, Any]]) -> str:
    lines: List[str] = []
    for row in candidates:
        code = str(row.get("intent_code") or "").strip()
        if not code:
            continue
        name = str(row.get("intent_name") or code).strip()
        rw = "W" if _is_write_row(row) else "R"
        desc = intent_text(row)
        prefix = f"{name}："
        if desc.startswith(prefix):
            desc = desc[len(prefix) :]
        desc = " ".join(desc.split())[:32]
        lines.append(f"{code}|{name}|{rw}|{desc}" if desc else f"{code}|{name}|{rw}")
    return "\n".join(lines)


def build_messages(
    query: str,
    role: Optional[str],
    candidates: Sequence[Dict[str, Any]],
    history: Optional[List[Dict[str, Any]]] = None,
    *,
    locale: Optional[str] = None,
    escalation: bool = False,
    mode: Optional[str] = None,
    write_options: Optional[Mapping[str, str]] = None,
) -> List[Dict[str, str]]:
    system = UNIFIED_SYSTEM_PROMPT
    norm_mode = (mode or "").strip().upper()
    if norm_mode == "READ":
        system += READ_MODE_PROMPT_ADDENDUM
    elif norm_mode == "OPERATE":
        system += OPERATE_MODE_PROMPT_ADDENDUM
    if locale and not str(locale).lower().startswith("zh"):
        system += f"\n当需要返回 clarify_question 时，请使用语言：{locale}。"
    if escalation:
        system += ESCALATION_NOTE
    cand_block = format_candidate_table(candidates)
    write_block = ""
    if norm_mode == "READ" and write_options:
        items = list(write_options.items())[:MAX_WRITE_OPTIONS_IN_PROMPT]
        lines = [f"{code}|{str(name or code).strip()[:28]}" for code, name in items]
        write_block = (
            "可识别写操作列表（仅在 purpose=WRITE_REQUEST 时填 write_intent_code，不可放入 selected_intents）：\n"
            + "\n".join(lines)
            + "\n"
        )
    user = (
        f"{role_line(role)}\n"
        f"{history_block(history)}"
        f"候选意图列表：\n{cand_block}\n"
        f"{write_block}"
        f"用户说：{query}"
    )
    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def should_escalate(
    parsed: ParsedUnifiedDecision,
    by_code: Mapping[str, Dict[str, Any]],
    candidates: Sequence[Dict[str, Any]],
    *,
    escalation_enabled: bool = True,
    rerank_degraded: bool = False,
    rerank_margin: Optional[float] = None,
    rerank_margin_threshold: float = 0.0,
    mode: Optional[str] = None,
) -> Tuple[bool, str]:
    """Objective escalation triggers (never sentence regexes)."""
    if not escalation_enabled:
        return False, "escalation_disabled"
    if parsed.purpose in ("CONSULTATION", "SOCIAL", "INFORMATION_ONLY"):
        return False, "non_action_purpose"
    if parsed.purpose == "WRITE_REQUEST" and (mode or "").strip().upper() == "READ" and parsed.confidence == "HIGH":
        return False, "read_mode_write_request"
    if parsed.need_clarify and parsed.clarify_question:
        return False, "already_clarifying"
    if parsed.confidence != "HIGH":
        return True, "low_or_medium_confidence"
    if parsed.read_or_write == "AMBIGUOUS":
        return True, "ambiguous_rw"
    if parsed.selected_intents:
        primary = parsed.selected_intents[0]
        primary_row = by_code.get(primary)
        if primary_row is not None and _is_write_row(primary_row):
            has_competing_read = any(
                not _is_write_row(c) for c in candidates if c.get("intent_code") != primary
            )
            if has_competing_read:
                return True, "write_vs_read_competition"
    if rerank_degraded:
        return True, "rerank_degraded"
    if rerank_margin_threshold > 0 and rerank_margin is not None and rerank_margin < rerank_margin_threshold:
        return True, "narrow_rerank_margin"
    if len(parsed.selected_intents) >= 2:
        return True, "multi_intent"
    return False, "fast_confident"


def _extract_content_text(resp: Any) -> str:
    if isinstance(resp, str):
        return resp
    if isinstance(resp, dict):
        choices = resp.get("choices") or []
        if choices and isinstance(choices[0], dict):
            msg = choices[0].get("message") or {}
            content = msg.get("content")
            if isinstance(content, str):
                return content
        content = resp.get("content")
        if isinstance(content, str):
            return content
    return ""


async def decide_unified(
    query: str,
    role: Optional[str],
    candidates: Sequence[Dict[str, Any]],
    by_code: Mapping[str, Dict[str, Any]],
    history: Optional[List[Dict[str, Any]]] = None,
    *,
    locale: Optional[str] = None,
    escalation_enabled: bool = True,
    rerank_degraded: bool = False,
    rerank_margin: Optional[float] = None,
    rerank_margin_threshold: float = 0.12,
    timeout_s: float = 8.0,
    max_intents: int = 3,
    mode: Optional[str] = None,
    write_options: Optional[Mapping[str, str]] = None,
) -> Optional[UnifiedDecision]:
    """Run fast structured routing (effort=none) + conditional low-effort escalation."""
    from common import llm_router

    if not candidates:
        return None
    valid_codes = {str(c.get("intent_code")): c for c in candidates if c.get("intent_code") in by_code}
    if not valid_codes:
        return None

    t0 = time.monotonic()
    fast_payload = {
        "messages": build_messages(
            query, role, candidates, history,
            locale=locale, escalation=False, mode=mode, write_options=write_options,
        ),
        "temperature": 0,
        "max_tokens": 160,
        "reasoning_effort": "none",
        "response_format": {"type": "json_object"},
    }
    try:
        fast_resp = await llm_router.call_chain(llm_router.SLOT.MAPPER, fast_payload, timeout=timeout_s)
    except Exception as exc:  # noqa: BLE001
        logger.warning("unified_decision fast pass failed: %s", type(exc).__name__)
        return None
    fast_ms = int((time.monotonic() - t0) * 1000)

    parsed = parse_unified_response(
        _extract_content_text(fast_resp), valid_codes,
        max_intents=max_intents, write_options=write_options,
    )
    if parsed is None:
        logger.warning("unified_decision fast pass returned invalid schema")
        return None

    escalate, reason = should_escalate(
        parsed,
        valid_codes,
        candidates,
        escalation_enabled=escalation_enabled,
        rerank_degraded=rerank_degraded,
        rerank_margin=rerank_margin,
        rerank_margin_threshold=rerank_margin_threshold,
        mode=mode,
    )
    if not escalate:
        return UnifiedDecision(
            parsed=parsed,
            escalated=False,
            escalation_reason=reason,
            fast_ms=fast_ms,
            escalate_ms=0,
            total_ms=fast_ms,
        )

    t1 = time.monotonic()
    esc_payload = {
        "messages": build_messages(
            query, role, candidates, history,
            locale=locale, escalation=True, mode=mode, write_options=write_options,
        ),
        "temperature": 0,
        "max_tokens": 384,
        "reasoning_effort": "low",
        "response_format": {"type": "json_object"},
    }
    try:
        esc_resp = await llm_router.call_chain(llm_router.SLOT.MAPPER, esc_payload, timeout=timeout_s)
        esc_ms = int((time.monotonic() - t1) * 1000)
        esc_parsed = parse_unified_response(
            _extract_content_text(esc_resp), valid_codes,
            max_intents=max_intents, write_options=write_options,
        )
        if esc_parsed is not None:
            return UnifiedDecision(
                parsed=esc_parsed,
                escalated=True,
                escalation_reason=reason,
                fast_ms=fast_ms,
                escalate_ms=esc_ms,
                total_ms=fast_ms + esc_ms,
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("unified_decision escalation pass failed (%s); keeping fast pass", type(exc).__name__)
        esc_ms = int((time.monotonic() - t1) * 1000)

    return UnifiedDecision(
        parsed=parsed,
        escalated=True,
        escalation_reason=f"{reason}:fallback_to_fast",
        fast_ms=fast_ms,
        escalate_ms=esc_ms,
        total_ms=fast_ms + esc_ms,
    )
