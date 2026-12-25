"""Unit & API contract tests for Blacklake operational-summary (P2.1 operating-v2)."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from smartbi.api import blacklake_metric as api
from smartbi.services import external_production as ep
from smartbi.services.factory_charts import blacklake_metric as svc


def _make_app(auth_method="internal", factory_id="LIUSHANMEN", role="system"):
    app = FastAPI()

    @app.middleware("http")
    async def inject_state(request, call_next):
        if auth_method is not None:
            request.state.auth_method = auth_method
        if factory_id is not None:
            request.state.factory_id = factory_id
        if role is not None:
            request.state.role = role
        return await call_next(request)

    app.include_router(api.router)
    return app


def _row(d, prod, proc, unit, good, defect, count):
    return {
        "report_date": d,
        "product_code": prod,
        "product_name": prod,
        "process_name": proc,
        "unit": unit,
        "good_qty": Decimal(str(good)),
        "defect_qty": Decimal(str(defect)),
        "report_count": count,
    }


@pytest.mark.asyncio
async def test_multi_unit_zero_defect_keeps_units_separate():
    rows = [
        _row(date(2026, 12, 23), "P1", "出料", "KG", "100.5", "0", 2),
        _row(date(2026, 12, 24), "P1", "气调", "盒", "200", "0", 3),
        _row(date(2026, 12, 24), "P2", "包装", "包", "50", "0", 1),
        _row(date(2026, 12, 24), "P3", "真空包装", "袋", "30", "0", 1),
        _row(date(2026, 12, 24), "P4", "修毛", "KG", "20", "0", 1),
    ]
    fake = ep.ExternalProduction(datetime(2026, 12, 25, 0, 4, 50, tzinfo=timezone.utc), rows)
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=fake)):
        res = await svc.operational_summary("LIUSHANMEN", date(2026, 12, 15), date(2026, 12, 24))
    assert res.status == "answered"
    assert res.report_days == 2
    assert res.report_count == 8
    assert res.process_count == 5
    assert res.product_count == 4
    assert res.nonzero_defect_rows == 0
    assert res.defect_rate_pct == "0"
    assert res.unit_totals == [
        {"unit": "盒", "goodQty": "200", "defectQty": "0"},
        {"unit": "KG", "goodQty": "120.5", "defectQty": "0"},
        {"unit": "包", "goodQty": "50", "defectQty": "0"},
        {"unit": "袋", "goodQty": "30", "defectQty": "0"},
    ]


@pytest.mark.asyncio
async def test_mixed_units_with_defect_returns_null_defect_rate():
    rows = [
        _row(date(2026, 12, 24), "P1", "出料", "KG", "100", "5", 2),
        _row(date(2026, 12, 24), "P2", "气调", "盒", "50", "0", 1),
    ]
    fake = ep.ExternalProduction(datetime(2026, 12, 25, 0, 4, 50, tzinfo=timezone.utc), rows)
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=fake)):
        res = await svc.operational_summary("LIUSHANMEN", date(2026, 12, 24), date(2026, 12, 24))
    assert res.nonzero_defect_rows == 1
    assert res.defect_rate_pct is None


@pytest.mark.asyncio
async def test_single_unit_with_defect_computes_exact_rate():
    rows = [
        _row(date(2026, 12, 24), "P1", "出料", "KG", "95", "5", 2),
    ]
    fake = ep.ExternalProduction(datetime(2026, 12, 25, 0, 4, 50, tzinfo=timezone.utc), rows)
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=fake)):
        res = await svc.operational_summary("LIUSHANMEN", date(2026, 12, 24), date(2026, 12, 24))
    assert res.defect_rate_pct == "5"


@pytest.mark.asyncio
async def test_empty_period_returns_no_data_and_null_rate():
    fake = ep.ExternalProduction(datetime(2026, 12, 25, 0, 4, 50, tzinfo=timezone.utc), [])
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=fake)):
        res = await svc.operational_summary("LIUSHANMEN", date(2026, 12, 25), date(2026, 12, 25))
    assert res.status == "no_data"
    assert res.defect_rate_pct is None
    assert res.unit_totals == []


def test_api_auth_boundaries_and_system_role_allowed():
    body = {"factoryId": "LIUSHANMEN", "startDate": "2026-12-15", "endDate": "2026-12-24"}
    summary = svc.OperationalSummary("answered", "2026-12-25T00:04:50+00:00", False, 1, 2, 1, 1, 1, 0, "0",
                                     [{"unit": "KG", "goodQty": "10", "defectQty": "0"}])

    with patch.object(svc, "operational_summary", AsyncMock(return_value=summary)):
        c_sys = TestClient(_make_app("internal", "LIUSHANMEN", "system"))
        r = c_sys.post(f"{api.PREFIX}/operational-summary", json=body)
        assert r.status_code == 200
        assert r.json()["data"]["reportCount"] == 2
        assert r.json()["data"]["defectRatePct"] == "0"

        c_noauth = TestClient(_make_app(None, "LIUSHANMEN", "system"))
        assert c_noauth.post(f"{api.PREFIX}/operational-summary", json=body).status_code == 401

        c_mismatch = TestClient(_make_app("internal", "F001", "system"))
        assert c_mismatch.post(f"{api.PREFIX}/operational-summary", json=body).status_code == 403

        c_denied = TestClient(_make_app("internal", "LIUSHANMEN", "warehouse_worker"))
        assert c_denied.post(f"{api.PREFIX}/operational-summary", json=body).status_code == 403

    nc = svc.OperationalSummary("not_configured", None, False, 0, 0, 0, 0, 0, 0, None, [])
    with patch.object(svc, "operational_summary", AsyncMock(return_value=nc)):
        c_sys = TestClient(_make_app("internal", "LIUSHANMEN", "system"))
        assert c_sys.post(f"{api.PREFIX}/operational-summary", json=body).status_code == 409
