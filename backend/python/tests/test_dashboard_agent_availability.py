"""Exercise the production ASGI routes without calling Gold or an LLM."""

from unittest.mock import AsyncMock

import pytest
from httpx import ASGITransport, AsyncClient

import main
from smartbi.agent import api


@pytest.mark.asyncio
@pytest.mark.parametrize("suffix", ["", "/stream"])
async def test_dashboard_custom_agent_switch(monkeypatch, suffix):
    monkeypatch.setenv("INTERNAL_API_SECRET", "qa-insights-test-secret")
    pool = AsyncMock(side_effect=AssertionError("request must stop before accessing Gold"))
    monkeypatch.setattr(api, "get_pg_pool", pool)
    headers = {"X-Internal-Secret": "qa-insights-test-secret", "X-Factory-Id": "F006"}
    path = "/api/smartbi/insights/custom" + suffix
    dates = {"start_date": "2026-11-03", "end_date": "2026-11-01"}
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        valid_dates = {**dates, "end_date": "2026-11-03"}
        monkeypatch.delenv("SMARTBI_AGENT_LAYER_ENABLED", raising=False)
        for disabled_flag in (None, "false", "yes", "1", " true "):
            if disabled_flag is not None:
                monkeypatch.setenv("SMARTBI_AGENT_LAYER_ENABLED", disabled_flag)
            disabled = await client.get(path, params=valid_dates, headers=headers)
            assert disabled.status_code == 503, disabled_flag
            assert disabled.json()["message"] == "Dashboard insights are disabled"

        monkeypatch.setenv("SMARTBI_AGENT_LAYER_ENABLED", "TRUE")
        enabled = await client.get(path, params=dates, headers=headers)
        assert enabled.status_code == 400
        assert enabled.json()["message"] == "start_date > end_date"
    pool.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize("price_view,expected_header", [("true", "true"), ("false", "false")])
async def test_custom_insight_local_model_busy_degrades_with_rbac(monkeypatch, price_view, expected_header):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from common.llm_router import LocalModelBusy

    monkeypatch.setenv("INTERNAL_API_SECRET", "qa-insights-test-secret")
    monkeypatch.setenv("SMARTBI_AGENT_LAYER_ENABLED", "true")
    monkeypatch.setattr(api, "get_settings", lambda: SimpleNamespace(llm_api_key="test-key", llm_base_url="http://x", llm_insight_model="m"))
    monkeypatch.setattr(api, "get_pg_pool", AsyncMock(return_value=object()))
    monkeypatch.setattr(api, "_is_restaurant", AsyncMock(return_value=False))

    @asynccontextmanager
    async def fake_analysis_result(_key):
        yield SimpleNamespace(entry=SimpleNamespace(hit=False), store=AsyncMock(), response_fields={})

    monkeypatch.setattr(api, "analysis_result", fake_analysis_result)

    class FakeOrch:
        def __init__(self, **kwargs):
            self.locale = kwargs["locale"]
            self._budget = SimpleNamespace(check_budget=AsyncMock(return_value=SimpleNamespace(tokens_used=10, tokens_cap=1000)))

        async def _gather_data(self, _factory, _period):
            return {
                "finance": {
                    "day_count": 5, "store_count": 2, "bill_count": 40, "customer_count": 0,
                    "total_revenue": 1234.56, "avg_bill_value": 30.86, "top_stores": [],
                },
                "top_products": [],
                "discount_breakdown": [],
            }

        async def answer_insight(self, *_args, **_kwargs):
            raise LocalModelBusy("insights", ["local_busy"])

    monkeypatch.setattr(api, "AgentOrchestrator", FakeOrch)
    headers = {
        "X-Internal-Secret": "qa-insights-test-secret",
        "X-Factory-Id": "F006",
        "X-User-Id": "1",
        "X-User-Role": "factory_super_admin",
        "X-SmartBI-Price-View": price_view,
    }
    async with AsyncClient(transport=ASGITransport(app=main.app), base_url="http://test") as client:
        resp = await client.get(
            "/api/smartbi/insights/custom",
            params={"start_date": "2026-10-30", "end_date": "2026-11-05"},
            headers=headers,
        )
    assert resp.status_code == 200, resp.text
    assert resp.headers["X-SmartBI-Price-View"] == expected_header
    body = resp.json()
    assert body["source"] == "degraded"
    assert body["cacheHit"] is False
    if price_view == "true":
        assert "1,234.56" in body["answer"]
        assert "订单数" in body["answer"]
        assert "门店数" not in body["answer"]
    else:
        assert "1,234.56" not in body["answer"]
        assert "¥" not in body["answer"]
        assert "营收" not in body["answer"]
