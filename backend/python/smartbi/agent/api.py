"""FastAPI router for Week 5 Agent layer — /api/smartbi/insights/custom.

The production router is registered even with SMARTBI_AGENT_LAYER_ENABLED off.
Disabled requests return 503 before querying data or calling the model.

Contract
--------
GET /api/smartbi/insights/custom
  ?start_date=YYYY-MM-DD  (required)
  &end_date=YYYY-MM-DD    (required)
  &question=<text>        (optional; default: "给我这段时间的经营分析建议")

Tenant scope: pulled from request.state.factory_id (set by
auth_middleware via JWT or X-Factory-Id header on internal calls).

Response: AgentOrchestrator.InsightResponse as JSON.
"""
from __future__ import annotations

import json
import logging
import os
from time import monotonic
from datetime import date, datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse, StreamingResponse

from common.llm_router import LocalModelBusy, is_complete_finish_reason
from smartbi.agent.insight_text import amounts_hidden_notice, dashboard_text, sales_coverage, strip_markdown
from smartbi.agent.orchestrator import (
    AgentOrchestrator, InsightResponse, RESULT_SOURCE_DEGRADED, RESULT_SOURCE_LLM,
    _operations_rule_insight, compact_data_summary,
    has_unverified_operating_answer, is_unverified_numeric_text,
)
from smartbi.config import get_cretas_pool, get_pg_pool, get_settings
from smartbi_compat.tenant import get_tenant_type
from common.smartbi_analysis_cache import (
    AnalysisCacheUnavailable, analysis_result, invalidate, normalize_question, request_scope, result_key,
)
from common.ai_output_language import DEFAULT_AI_LOCALE, request_ai_locale
from smartbi.services.insights.answer_language import MESSAGES

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/insights", tags=["Agent Insights"])


def require_agent_layer() -> None:
    # Match the former route-registration condition. Pruner-only values do not enable requests.
    if os.getenv("SMARTBI_AGENT_LAYER_ENABLED", "false").lower() != "true":
        raise HTTPException(status_code=503, detail="Dashboard insights are disabled")

DEFAULT_QUESTION = "给我这段时间的经营分析建议，重点关注营业额、门店表现和折扣结构。"
OPERATIONS_QUESTION = "给我这段时间的经营分析建议，重点关注订单量和门店运营。"
FACTORY_QUESTION = "请根据所选区间实际可用的销售数据给出经营分析建议。"
FACTORY_OPERATIONS_QUESTION = "请根据所选区间有记录的订单给出经营分析建议。"
PRICE_VIEW_HEADER = "X-SmartBI-Price-View"
PROMPT_VERSION = "dashboard-executive-insight-v3"
MODEL_VERSION = "insights-routing-v1"

# POS sales visibility does not grant access to Gold's separate cost/profit facts.
_OPERATIONAL_FIELDS = ("day_count", "store_count", "bill_count", "customer_count")
_SALES_FIELDS = ("total_revenue", "avg_bill_value", "avg_per_capita", "top_stores")

def _price_visible(request: Request) -> bool:
    # Only the secret-authenticated Java relay can attest its configured decision.
    return (getattr(request.state, "auth_method", None) == "internal"
            and bool(getattr(request.state, "role", None))
            and bool(getattr(request.state, "user_id", None))
            and request.headers.get(PRICE_VIEW_HEADER) == "true")


async def _is_restaurant(factory_id: str) -> bool:
    pool = await get_cretas_pool()
    if pool is not None:
        async with pool.acquire() as conn:
            try:
                return (await get_tenant_type(factory_id, conn)).is_restaurant_tenant
            except ValueError:
                logger.warning("Dashboard insight tenant type unverified for %s", factory_id)
    return False


def _scope_data(data: dict, price_visible: bool, restaurant: bool, period) -> dict:
    fields = _OPERATIONAL_FIELDS + _SALES_FIELDS if price_visible else _OPERATIONAL_FIELDS
    finance = {key: data["finance"][key] for key in fields if key in data["finance"]}
    start, end = period
    coverage = {"window_days": (end - start).days + 1, "data_days": finance.get("day_count") or 0,
                "restaurant": restaurant}
    if not restaurant:
        finance.pop("store_count", None)
        finance.pop("top_stores", None)
    if price_visible:
        return {**data, "finance": finance, "coverage": coverage}

    return {
        "finance": {key: value for key, value in finance.items() if value is not None},
        "top_products": [],
        "discount_breakdown": [],
        "coverage": coverage,
    }


def _question(question: Optional[str], price_visible: bool, restaurant: bool) -> str:
    if question and len(normalize_question(question)) > 500:
        raise HTTPException(status_code=400, detail="question too long (max 500 chars)")
    if price_visible:
        return normalize_question(question or (DEFAULT_QUESTION if restaurant else FACTORY_QUESTION))
    if not question or is_unverified_numeric_text(question):
        return OPERATIONS_QUESTION if restaurant else FACTORY_OPERATIONS_QUESTION
    return normalize_question(question)


def _dashboard_cache_scope(request: Request):
    scope = request_scope(request)
    if (scope is None and getattr(request.state, "auth_method", None) == "internal"
            and request_ai_locale(request) != DEFAULT_AI_LOCALE):
        return request_scope(request, permission="internal:no-role")
    return scope


def _cache_key(scope, price_visible: bool, question: str, period, data, model: str):
    return result_key(scope, "dashboard-executive-insight", (period, data, model, price_visible),
                      prompt_version=PROMPT_VERSION, model_version=MODEL_VERSION, question=question)


def _busy_rule_insight(data: dict, price_visible: bool, locale: str) -> str:
    """Deterministic fallback when the local model is busy; preserves RBAC price masking."""
    if not price_visible:
        return _operations_rule_insight(data, locale)
    coverage = data.get("coverage") or {}
    if coverage.get("data_days") == 0:
        return sales_coverage(coverage, locale)
    finance = data.get("finance") or {}
    restaurant = bool(coverage.get("restaurant"))
    rev = finance.get("total_revenue")
    bills = finance.get("bill_count")
    avg_bill = finance.get("avg_bill_value")
    stores = finance.get("store_count") if restaurant else None
    days = finance.get("day_count")
    if locale == "en-US":
        parts = []
        if rev is not None:
            parts.append(f"Total revenue: {float(rev):,.2f} CNY")
        if bills is not None:
            parts.append(f"{'Bills' if restaurant else 'Orders'}: {bills:,}")
        if avg_bill is not None:
            parts.append(f"Average {'bill' if restaurant else 'order'} value: {float(avg_bill):,.2f} CNY")
        if stores is not None:
            parts.append(f"Stores: {stores:,}")
        if days is not None:
            parts.append(f"Days with data: {days:,}")
        return (". ".join(parts) + ". " if parts else "") + "AI analysis is temporarily busy; showing verified summary figures."
    if locale == "it-IT":
        parts = []
        if rev is not None:
            parts.append(f"Ricavi totali: {float(rev):,.2f} CNY")
        if bills is not None:
            parts.append(f"{'Scontrini' if restaurant else 'Ordini'}: {bills:,}")
        if avg_bill is not None:
            parts.append(f"Valore medio {'scontrino' if restaurant else 'ordine'}: {float(avg_bill):,.2f} CNY")
        if stores is not None:
            parts.append(f"Negozi: {stores:,}")
        if days is not None:
            parts.append(f"Giorni con dati: {days:,}")
        return (". ".join(parts) + ". " if parts else "") + "L’analisi AI è temporaneamente occupata; vengono mostrati i riepiloghi verificati."
    parts = []
    if rev is not None:
        parts.append(f"总营收 ¥{float(rev):,.2f}")
    if bills is not None:
        parts.append(f"{'账单数' if restaurant else '订单数'} {bills:,} 单")
    if avg_bill is not None:
        parts.append(f"{'客单价' if restaurant else '笔均金额'} ¥{float(avg_bill):,.2f}")
    if stores is not None:
        parts.append(f"门店数 {stores:,} 家")
    if days is not None:
        parts.append(f"有数据 {days:,} 天")
    prefix = "本期" + "，".join(parts) + "。" if parts else ""
    return prefix + "AI 解读服务当前繁忙，已先展示核实后的汇总指标，请稍后重试获取建议。"


async def _read_cached_answer(cached, scope, price_visible: bool, coverage: dict, locale: str) -> tuple[str, bool]:
    answer = cached.entry.value.get("answer")
    if isinstance(answer, str):
        if (price_visible or answer == sales_coverage(coverage, locale)
                or not has_unverified_operating_answer(strip_markdown(answer))):
            return dashboard_text(answer, coverage, locale), True
    # Older or malformed entries can bypass generation-time validation.
    try:
        await invalidate(scope, cached.entry.token)
    except AnalysisCacheUnavailable:
        logger.warning("Could not remove invalid dashboard insight result")
    message = (MESSAGES.get(locale, {}).get("unavailable", "经营洞察生成失败，请重试。")
               if price_visible else amounts_hidden_notice(locale))
    return message, False


def _parse_date(s: str, field: str) -> date:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise HTTPException(
            status_code=400,
            detail=f"{field} must be YYYY-MM-DD, got {s!r}",
        )


@router.get("/custom")
async def get_insights_custom(
    request: Request,
    start_date: str = Query(..., description="YYYY-MM-DD inclusive"),
    end_date: str = Query(..., description="YYYY-MM-DD inclusive"),
    question: Optional[str] = Query(None, description="User question; defaults to general insight prompt"),
):
    factory_id = getattr(request.state, "factory_id", None)
    if not factory_id:
        raise HTTPException(status_code=401, detail="tenant context not set")

    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise HTTPException(status_code=400, detail="start_date > end_date")

    price_visible = _price_visible(request)

    settings = get_settings()
    if not settings.llm_api_key:
        raise HTTPException(status_code=503, detail="LLM not configured")

    restaurant = await _is_restaurant(factory_id)
    q = _question(question, price_visible, restaurant)
    pool = await get_pg_pool()
    orch = AgentOrchestrator(
        pool=pool,
        llm_base_url=settings.llm_base_url,
        llm_api_key=settings.llm_api_key,
        llm_model=settings.llm_insight_model,
        price_visible=price_visible,
        locale=request_ai_locale(request),
        restaurant=restaurant,
    )
    cache_scope = _dashboard_cache_scope(request)
    started = monotonic()
    period = start, end
    data = _scope_data(await orch._gather_data(factory_id, period), price_visible, restaurant, period)
    async with analysis_result(
        _cache_key(cache_scope, price_visible, q, period, data, settings.llm_insight_model),
    ) as cached:
        if cached.entry.hit:
            budget = await orch._budget.check_budget(factory_id)
            answer, valid = await _read_cached_answer(cached, cache_scope, price_visible, data["coverage"], orch.locale)
            result = InsightResponse(answer, "cache" if valid else "degraded", 0, budget.tokens_used,
                                     budget.tokens_cap, int((monotonic() - started) * 1000), data_summary=data)
            cache_fields = cached.response_fields if valid else {"cacheHit": False}
        else:
            try:
                result = await orch.answer_insight(factory_id, q, period, current_data=data)
            except LocalModelBusy as exc:
                logger.warning(
                    "Dashboard custom insights local model busy: factory=%s range=%s..%s slot=%s reason=%s",
                    factory_id, start_date, end_date, exc.slot, exc.reason,
                )
                budget = await orch._budget.check_budget(factory_id)
                result = InsightResponse(
                    _busy_rule_insight(data, price_visible, orch.locale),
                    RESULT_SOURCE_DEGRADED,
                    0,
                    budget.tokens_used,
                    budget.tokens_cap,
                    int((monotonic() - started) * 1000),
                    data_summary=data,
                )
                cache_fields = {"cacheHit": False}
            else:
                if (result.source == RESULT_SOURCE_LLM and result.answer.strip()
                        and is_complete_finish_reason(result.finish_reason)):
                    await cached.store({"answer": result.answer})
                cache_fields = cached.response_fields
        return JSONResponse(
            content=jsonable_encoder({**result.to_dict(), **cache_fields}),
            headers={PRICE_VIEW_HEADER: str(price_visible).lower()},
        )


@router.get("/custom/stream")
async def get_insights_custom_stream(
    request: Request,
    start_date: str = Query(..., description="YYYY-MM-DD inclusive"),
    end_date: str = Query(..., description="YYYY-MM-DD inclusive"),
    question: Optional[str] = Query(None, description="User question; defaults to general insight prompt"),
):
    """SSE variant of /custom. Send status first, then validated plain text."""
    factory_id = getattr(request.state, "factory_id", None)
    if not factory_id:
        raise HTTPException(status_code=401, detail="tenant context not set")

    start = _parse_date(start_date, "start_date")
    end = _parse_date(end_date, "end_date")
    if start > end:
        raise HTTPException(status_code=400, detail="start_date > end_date")

    price_visible = _price_visible(request)
    locale = request_ai_locale(request)

    settings = get_settings()
    if not settings.llm_api_key:
        raise HTTPException(status_code=503, detail="LLM not configured")

    restaurant = await _is_restaurant(factory_id)
    q = _question(question, price_visible, restaurant)
    pool = await get_pg_pool()
    orch = AgentOrchestrator(
        pool=pool,
        llm_base_url=settings.llm_base_url,
        llm_api_key=settings.llm_api_key,
        llm_model=settings.llm_insight_model,
        price_visible=price_visible,
        locale=locale,
        restaurant=restaurant,
    )

    async def event_generator():
        try:
            cache_scope = _dashboard_cache_scope(request)
            started = monotonic()
            period = start, end
            data = _scope_data(await orch._gather_data(factory_id, period), price_visible, restaurant, period)
            async with analysis_result(
                _cache_key(cache_scope, price_visible, q, period, data, settings.llm_insight_model),
            ) as cached:
                if cached.entry.hit:
                    budget = await orch._budget.check_budget(factory_id)
                    answer, valid = await _read_cached_answer(cached, cache_scope, price_visible, data["coverage"], locale)
                    cache_fields = cached.response_fields if valid else {"cacheHit": False, "degraded": True}
                    events = [
                        {"type": "meta", "source": "cache" if valid else "degraded",
                         "tokens_used_today": budget.tokens_used,
                         "tokens_cap": budget.tokens_cap, "data_summary_compact": compact_data_summary(data),
                         **cache_fields},
                        {"type": "delta", "text": answer},
                        {"type": "done", "tokens": 0, "elapsed_ms": int((monotonic() - started) * 1000),
                         **cache_fields},
                    ]
                    for event in events:
                        yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
                    return
                async for event in orch.stream_insight(factory_id, q, period, current_data=data):
                    if event["type"] == "done":
                        answer = event.pop("completed_answer", None)
                        if answer:
                            await cached.store({"answer": answer})
                        event.update(cached.response_fields)
                    yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
        except Exception as e:
            logger.exception("stream_insight failed: %s", e)
            message = MESSAGES.get(locale, {}).get("unavailable", "经营洞察生成失败，请重试。")
            err = {"type": "error", "message": message}
            yield f"data: {json.dumps(err, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            PRICE_VIEW_HEADER: str(price_visible).lower(),
            "X-Accel-Buffering": "no",  # Disable nginx buffering for true streaming
        },
    )
