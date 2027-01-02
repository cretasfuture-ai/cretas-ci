"""Manual and incremental edits share the same tenant-bound chart execution path."""
import logging
from datetime import date
from typing import Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from common.tenant_identity import require_same_factory
from smartbi.services.factory_charts.explorer_ai import (
    _normalize_view_patch,
    ai_edit_chart_spec,
    build_fact_summary,
)
from smartbi.services.factory_charts.explorer_catalog import FactoryChartSpec, deep_merge_patch, label
from smartbi.services.factory_charts.explorer_engine import (
    build_catalog_payload,
    execute_explorer_drilldown,
    execute_explorer_explain,
    execute_explorer_query,
)
from smartbi.services.factory_charts.explorer_views import (
    delete_saved_view,
    list_saved_views,
    upsert_saved_view,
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


class ChatHistoryTurn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Literal["user", "assistant"]
    text: str = Field(min_length=1, max_length=1000)


class EditBody(Body):
    currentSpec: dict
    instruction: str = Field(min_length=1, max_length=4000)
    locale: Literal["zh-CN", "en-US", "it-IT"] | None = None
    history: list[ChatHistoryTurn] | None = Field(default=None, max_length=12)
    viewOptions: dict | None = None


class SaveViewBody(Body):
    dataset: str = Field(min_length=1, max_length=40)
    name: str = Field(min_length=1, max_length=32)
    spec: dict
    viewOptions: dict | None = None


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
    alt_catalogs = {}
    for ds in catalog.get("datasets", []):
        ds_id = ds.get("id")
        if ds_id and ds_id != catalog["dataset"]:
            try:
                alt_catalogs[ds_id] = await build_catalog_payload(
                    tenant, spec.filters.startDate, spec.filters.endDate, ds_id, role, locale, request
                )
            except Exception:
                logger.warning("Failed to build alternate catalog for %s", ds_id, exc_info=True)
    fact_summary = None
    try:
        current_query = await execute_explorer_query(tenant, request, body.currentSpec, role, locale)
        fact_summary = build_fact_summary(current_query, body.currentSpec, catalog)
    except Exception:
        logger.warning("Failed to compute current fact summary for AI copilot", exc_info=True)
    edit = await ai_edit_chart_spec(
        body.currentSpec,
        body.instruction,
        catalog,
        locale,
        history=[t.model_dump() for t in (body.history or [])],
        view_options=body.viewOptions,
        fact_summary=fact_summary,
        alt_catalogs=alt_catalogs or None,
    )
    result = None
    if edit["patch"]:
        merged = deep_merge_patch(body.currentSpec, edit["patch"])
        result = await execute_explorer_query(tenant, request, merged, role, locale)
    return dict(**edit, result=result)


@router.post("/ai-edit")
async def ai_edit(request: Request, body: EditBody):
    tenant, role, locale = _identity(request, body.factoryId)
    return await _respond(_edit(tenant, request, body, role, body.locale or locale), body.locale or locale)


@router.post("/explain")
async def explain(request: Request, body: DrillBody):
    tenant, role, locale = _identity(request, body.factoryId)
    return await _respond(
        execute_explorer_explain(tenant, request, body.spec, body.xValue, body.seriesValue, role, locale),
        locale,
    )


@router.get("/views")
async def get_views(request: Request, dataset: str, factory_id: str | None = None):
    tenant, _, locale = _identity(request, factory_id)
    return await _respond(list_saved_views(tenant, dataset), locale)


@router.post("/views")
async def create_view(request: Request, body: SaveViewBody):
    tenant, _, locale = _identity(request, body.factoryId)
    try:
        validated = FactoryChartSpec.model_validate(body.spec).model_dump(mode="json")
    except ValidationError:
        raise HTTPException(422, label("invalid", locale)) from None
    if validated["dataset"] != body.dataset:
        raise HTTPException(422, label("invalid", locale))
    clean_opts = _normalize_view_patch(body.viewOptions or {})
    created_by = str(getattr(request.state, "username", "") or getattr(request.state, "user_id", "") or "")
    return await _respond(
        upsert_saved_view(tenant, body.dataset, body.name, validated, clean_opts, created_by),
        locale,
    )


@router.delete("/views/{view_id}")
async def remove_view(request: Request, view_id: str, dataset: str, factory_id: str | None = None):
    tenant, _, locale = _identity(request, factory_id)
    return await _respond(delete_saved_view(tenant, dataset, view_id), locale)
