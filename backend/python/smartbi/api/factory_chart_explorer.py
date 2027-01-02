"""Manual and incremental edits share the same tenant-bound chart execution path."""
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from common.tenant_identity import require_same_factory
from smartbi.services.factory_charts.explorer_ai import ai_edit_chart_spec
from smartbi.services.factory_charts.explorer_catalog import FactoryChartSpec, deep_merge_patch, label
from smartbi.services.factory_charts.explorer_engine import (
    build_catalog_payload,
    execute_explorer_drilldown,
    execute_explorer_query,
)
from smartbi_compat._rbac_role import ANALYTICS_READ_ROLES
from smartbi_compat.finance_locale import request_language

router = APIRouter(prefix="/factory/explorer", tags=["Factory Chart Explorer"])
logger = logging.getLogger(__name__)


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid")
    factoryId: str | None = None


class QueryBody(Body):
    spec: dict


class DrillBody(QueryBody):
    xValue: str
    seriesValue: str | None = None
    limit: int = Field(default=100, ge=1, le=100)


class EditBody(Body):
    currentSpec: dict
    instruction: str = Field(min_length=1, max_length=4000)
    locale: Literal["zh-CN", "en-US", "it-IT"] | None = None


def _identity(request, claimed):
    tenant = require_same_factory(request, claimed)
    role = getattr(request.state, "role", None)
    locale = request_language(request)
    if role not in ANALYTICS_READ_ROLES:
        raise HTTPException(403, label("forbidden", locale))
    return tenant, role, locale


async def _respond(operation, locale):
    try:
        return {"success": True, "data": await operation, "message": ""}
    except HTTPException:
        raise
    except Exception:
        logger.exception("Factory chart read failed")
        return {"success": False, "data": None, "message": label("read", locale)}


@router.get("/catalog")
async def catalog(
    request: Request,
    factory_id: str | None = None,
    startDate: date | None = None,
    endDate: date | None = None,
    dataset: str | None = None,
):
    tenant, role, locale = _identity(request, factory_id)
    return await _respond(
        build_catalog_payload(tenant, startDate, endDate, dataset, role, locale, request), locale
    )


@router.post("/query")
async def query(request: Request, body: QueryBody):
    tenant, role, locale = _identity(request, body.factoryId)
    return await _respond(execute_explorer_query(tenant, request, body.spec, role, locale), locale)


@router.post("/drilldown")
async def drilldown(request: Request, body: DrillBody):
    tenant, role, locale = _identity(request, body.factoryId)
    return await _respond(
        execute_explorer_drilldown(
            tenant, request, body.spec, body.xValue, body.seriesValue, role, locale, limit=body.limit
        ),
        locale,
    )


async def _edit(tenant, request, body, role, locale):
    try:
        spec = FactoryChartSpec.model_validate(body.currentSpec)
    except ValidationError:
        raise HTTPException(422, label("invalid", locale)) from None
    catalog = await build_catalog_payload(
        tenant, spec.filters.startDate, spec.filters.endDate, spec.dataset, role, locale, request
    )
    edit = await ai_edit_chart_spec(body.currentSpec, body.instruction, catalog, locale)
    result = None
    if edit["patch"]:
        merged = deep_merge_patch(body.currentSpec, edit["patch"])
        result = await execute_explorer_query(tenant, request, merged, role, locale)
    return dict(**edit, result=result)


@router.post("/ai-edit")
async def ai_edit(request: Request, body: EditBody):
    tenant, role, locale = _identity(request, body.factoryId)
    return await _respond(_edit(tenant, request, body, role, body.locale or locale), body.locale or locale)
