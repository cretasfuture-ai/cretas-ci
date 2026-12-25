"""Internal structured Blacklake metric API for the Java unified AI entry (B476).

Only Java calls this, with ``X-Internal-Secret`` + ``X-Factory-Id`` / ``X-User-Role`` / ``X-User-Id``
(auth_middleware INTERNAL_ONLY_PREFIXES). The body carries the decision model's structured
parameters; nothing here reads the user's sentence.
"""
from __future__ import annotations

import logging
from datetime import date
from typing import Literal, Optional

from fastapi import APIRouter, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field

from common.ai_output_language import request_ai_locale
from smartbi.services.factory_charts import blacklake_metric

logger = logging.getLogger(__name__)

PREFIX = "/api/internal/smartbi/blacklake-metric"
router = APIRouter(prefix=PREFIX)


class MetricBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factory_id: str = Field(alias="factoryId", min_length=1, max_length=128)
    metric: Literal[
        "good",
        "defects",
        "defect_rate",
        "yield",
        "finished_receipt",
        "stock",
        "stock_movement",
        "work_order",
        "purchase_order",
        "sale_order",
        "bom_variance",
        "partner_ledger",
        "process_cost",
        "overview",
        "invoicing_detail",
        "process_task",
        "purchase_requirement",
        "outsource",
        "partner_price",
        "ar_document",
    ]
    start_date: date = Field(alias="startDate")
    end_date: date = Field(alias="endDate")
    scope: Optional[Literal["finished", "process", "all_stages"]] = None
    unit: Optional[str] = Field(default=None, max_length=16)
    keyword: Optional[str] = Field(default=None, max_length=64)


class OperationalSummaryBody(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factory_id: str = Field(alias="factoryId", min_length=1, max_length=128)
    start_date: date = Field(alias="startDate")
    end_date: date = Field(alias="endDate")


def _fail(status: int, code: str, message: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"success": False, "code": code, "message": message, "data": None})


@router.post("/query")
async def query_metric(body: MetricBody, request: Request):
    from smartbi_compat._rbac_role import ANALYTICS_READ_ROLES

    state = request.state
    if getattr(state, "auth_method", None) != "internal":
        return _fail(401, "INTERNAL_AUTH_REQUIRED", "Internal authentication required")
    if getattr(state, "factory_id", None) != body.factory_id:
        return _fail(403, "FACTORY_MISMATCH", "X-Factory-Id 与请求工厂不一致")
    if getattr(state, "role", None) not in ANALYTICS_READ_ROLES:
        return _fail(403, "ROLE_DENIED", "当前身份没有经营分析查看权限")
    query = blacklake_metric.MetricQuery(body.metric, body.start_date, body.end_date, body.scope, body.unit or "", body.keyword or "")
    try:
        query.validate()
    except ValueError as exc:
        return _fail(422, "INVALID_QUERY", str(exc))
    try:
        result = await blacklake_metric.answer(request, body.factory_id, query, request_ai_locale(request))
    except Exception:
        logger.warning("[blacklake-metric] read failed for %s", body.factory_id, exc_info=True)
        return _fail(503, "SOURCE_UNAVAILABLE", "黑湖快照读取失败")
    if result.status == "not_configured":
        return _fail(409, "NOT_CONFIGURED", result.text)
    data = {
        "answer": result.text, "status": result.status, "metric": body.metric, "scope": result.scope,
        "startDate": body.start_date.isoformat(), "endDate": body.end_date.isoformat(),
        "source": "blacklake", "collectedAt": result.collected_at, "stale": result.stale,
    }
    if result.chart_config:
        data["chartConfig"] = result.chart_config
    return {
        "success": True,
        "message": None,
        "data": data,
    }


@router.post("/operational-summary")
async def query_operational_summary(body: OperationalSummaryBody, request: Request):
    from smartbi_compat._rbac_role import ANALYTICS_READ_ROLES

    state = request.state
    if getattr(state, "auth_method", None) != "internal":
        return _fail(401, "INTERNAL_AUTH_REQUIRED", "Internal authentication required")
    if getattr(state, "factory_id", None) != body.factory_id:
        return _fail(403, "FACTORY_MISMATCH", "X-Factory-Id 与请求工厂不一致")
    if getattr(state, "role", None) not in (ANALYTICS_READ_ROLES | {"system"}):
        return _fail(403, "ROLE_DENIED", "当前身份没有经营分析查看权限")
    try:
        res = await blacklake_metric.operational_summary(body.factory_id, body.start_date, body.end_date)
    except ValueError as exc:
        return _fail(422, "INVALID_QUERY", str(exc))
    except Exception:
        logger.warning("[blacklake-metric] operational-summary failed for %s", body.factory_id, exc_info=True)
        return _fail(503, "SOURCE_UNAVAILABLE", "黑湖快照读取失败")
    if res.status == "not_configured":
        return _fail(409, "NOT_CONFIGURED", "本厂未启用黑湖生产来源。")
    return {
        "success": True,
        "message": None,
        "data": {
            "source": "blacklake",
            "status": res.status,
            "startDate": body.start_date.isoformat(),
            "endDate": body.end_date.isoformat(),
            "collectedAt": res.collected_at,
            "stale": res.stale,
            "reportDays": res.report_days,
            "reportCount": res.report_count,
            "processCount": res.process_count,
            "productCount": res.product_count,
            "rowCount": res.row_count,
            "nonzeroDefectRows": res.nonzero_defect_rows,
            "defectRatePct": res.defect_rate_pct,
            "unitTotals": res.unit_totals,
            "workOrders": res.work_orders,
            "finishedReceipts": res.finished_receipts,
            "inventory": res.inventory,
            "procurement": res.procurement,
            "salesFulfillment": res.sales_fulfillment,
            "bom": res.bom,
            "partnerLedger": res.partner_ledger,
            "purchaseRequirementShortageCount": res.purchase_requirement_shortage_count,
            "outsourceTaskCount": res.outsource_task_count,
            "outsourceOpenCount": res.outsource_open_count,
            "unreturnedWorkOrderCount": res.unreturned_work_order_count,
            "overdueReceivableCount": res.overdue_receivable_count,
        },
    }
