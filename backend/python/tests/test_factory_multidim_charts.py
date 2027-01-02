"""Selected-product Gold and chart contracts, with synthetic production facts."""
from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pandas as pd
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from smartbi.api import factory_production_gold as gold
from smartbi.services.factory_charts import cost_scope as secret
from smartbi.services.factory_charts import cross_dimension as cross
from smartbi.services.factory_charts.engine import Dataset, build, factory_candidates


DAY = date(2026, 1, 1)
NEXT = date(2026, 1, 2)
FIELDS = tuple(gold._ROLLUP_COST_COLUMNS)
SOURCE = "production · 已完成生产批次"


def _row(day, pid, qty, good, cost):
    return dict(factory_id="F006", stat_date=day, product_type_id=pid, batch_count=1,
                total_planned_qty=qty + 1, total_actual_qty=qty, total_good_qty=good,
                avg_yield_rate=11, total_material_cost=cost, total_labor_cost=None,
                total_equipment_cost=None, total_other_cost=None, total_cost=cost,
                version=1, updated_at=None)


@pytest.fixture
def api(monkeypatch):
    rows = [_row(DAY, "A", 10, 5, 12), _row(DAY, "B", 20, 20, 800), _row(NEXT, "B", 5, 4, 900)]
    facts = [dict(stat_date=r["stat_date"], product_type_id=r["product_type_id"],
                  unit="kg" if r["product_type_id"] == "A" else "盒",
                  actual_qty=r["total_actual_qty"], good_qty=r["total_good_qty"]) for r in rows]
    facts.append(dict(stat_date=DAY, product_type_id="C", actual_qty=999, good_qty=0, unit="袋"))
    state = SimpleNamespace(role="finance_manager", service=False, rows=rows, facts=facts,
                            scope=AsyncMock(return_value=secret.CostScope(secret.FULL)))

    async def query(factory, start, end, **filters):
        assert factory == "F006"
        if filters.get("all_products_only"):
            return [], None
        ids = filters.get("product_type_ids", [filters.get("product_type_id")])
        return [row for row in state.rows if row["product_type_id"] in ids], None

    state.query = AsyncMock(side_effect=query)
    monkeypatch.setattr(gold, "_query_gold", state.query)
    monkeypatch.setattr(gold, "_query_fact_product_rows", AsyncMock(return_value=(facts, None)))
    monkeypatch.setattr(secret, "resolve_cost_scope", state.scope)
    app = FastAPI()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.factory_id = "F006"
        request.state.role = state.role
        if state.service:
            request.state.auth_method = "internal"
        return await call_next(request)

    app.include_router(gold.router, prefix="/api/smartbi")
    with TestClient(app) as client:
        def get(path="cost-structure", **params):
            response = client.get("/api/smartbi/factory/" + path, params=params)
            assert response.status_code == 200 and response.json()["success"]
            return response.json()["data"]
        state.client = client
        state.get = get
        yield state


@pytest.mark.asyncio
async def test_gold_selection_sql_keeps_tenant_and_date_bindings(monkeypatch):
    pool, conn = MagicMock(), MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    conn.execute, conn.fetch = AsyncMock(), AsyncMock(return_value=[])
    monkeypatch.setattr("smartbi.config.get_pg_pool", AsyncMock(return_value=pool))
    assert await gold._query_gold("F006", DAY, NEXT, product_type_ids=["A", "B"]) == ([], None)
    sql, *args = conn.fetch.await_args.args
    assert "factory_id = $1 AND stat_date >= $2 AND stat_date <= $3 AND product_type_id = ANY($4)" in sql
    assert args == ["F006", DAY, NEXT, ["A", "B"]]
    conn.execute.assert_awaited_once_with("SELECT set_config('app.factory_id', $1, false)", "F006")


def test_blank_selection_and_legacy_single_trend(api):
    assert api.get(productTypeId=" ", productTypeIds=" , ") == {"rows": [], "summary": {}}
    api.query.assert_awaited_once_with("F006", None, None, all_products_only=True)
    data = api.get("yield-trend", productTypeId="A", productTypeIds=", ")
    assert set(data) == {"trend", "productTypeId"}
    assert data["trend"][0]["avgYieldRate"] == 50
    assert api.query.await_args.kwargs == {"product_type_id": "A"}


def test_single_product_and_null_cost(api):
    api.rows[0].update(total_cost=None, total_material_cost=None, total_labor_cost=0)
    data = api.get(productTypeId=" A ")
    assert data["productTypeId"] == "A" and data["productTypeIds"] == ["A"]
    assert data["summary"]["quantityByUnit"] == {"kg": 10}
    for item in [*data["rows"], data["summary"]]:
        assert item["totalCost"] is None and item["totalLaborCost"] == 0
        assert item["totalActualQty"] == 10 and item["avgYieldRate"] == 50


def test_selected_cost_full_scope_and_weighted_yield(api):
    data = api.get(productTypeId=" A ", productTypeIds=" B,, A, B ")
    api.query.assert_awaited_once_with("F006", None, None, product_type_ids=["A", "B"])
    assert api.scope.await_args.args[1:] == ("F006", ["A", "B"])
    assert data["productTypeIds"] == ["A", "B"] and data["productTypeId"] is None
    assert "costScope" not in data and secret.MARKER not in data
    first, second = data["rows"]
    assert first["batchCount"] == 2 and first["totalPlannedQty"] == 32 and first["totalGoodQty"] == 25
    assert first["totalActualQty"] is None and first["actualQtyByUnit"] == {"kg": 10, "盒": 20}
    assert first["avgYieldRate"] == 75 and first["totalCost"] == 812 and first["totalOtherCost"] is None
    assert second["avgYieldRate"] == 80 and second["totalActualQty"] == 5
    summary = data["summary"]
    assert summary["totalActualQty"] is None and summary["quantityByUnit"] == {"kg": 10, "盒": 25}
    assert summary["avgYieldRate"] == 76.67 and summary["yieldBatchCount"] == 3
    assert summary["totalCost"] == summary["totalMaterialCost"] == 1712
    assert summary["totalLaborCost"] is None


@pytest.mark.parametrize("path", ["cost-structure", "yield-trend"])
def test_scoped_cost_rebuilt_without_hidden_product(api, path):
    api.scope.return_value = secret.CostScope(secret.SCOPED, frozenset({"A"}))
    data = api.get(path, productTypeId="A", productTypeIds="B, A")
    assert data["costScope"] == secret.rollup_annotation(api.scope.return_value, 1)
    first, second = data.get("trend", data.get("rows"))
    assert first["totalCost"] == 12 and second["totalCost"] is None
    assert first["avgYieldRate"] == 75 and first["totalActualQty"] is None
    assert second["avgYieldRate"] == 80 and second["totalActualQty"] == 5
    if path == "cost-structure":
        assert data["summary"]["totalCost"] == data["summary"]["totalMaterialCost"] == 12
        assert all(second[field] is None for field in FIELDS)


@pytest.mark.parametrize("path", ["cost-structure", "yield-trend"])
@pytest.mark.parametrize("case", ["single", "unavailable", "viewer", "service"])
def test_visibility_and_markers(api, path, case):
    api.role = "viewer" if case in ("viewer", "service") else "finance_manager"
    api.service = case == "service"
    api.scope.return_value = secret.unavailable() if case == "unavailable" else secret.CostScope(secret.SCOPED)
    params = {"productTypeIds": "A,B"}
    if case == "single":
        params = {"productTypeId" if path == "cost-structure" else "productTypeIds": "B"}
    data = api.get(path, **params)
    items = data["trend"] if path == "yield-trend" else [*data["rows"], data["summary"]]
    fields = ("totalCost",) if path == "yield-trend" else FIELDS
    assert items and all(item["yieldBatchCount"] > 0 for item in items)
    if case == "service":
        assert items[0]["totalCost"] == 812
    else:
        assert all(item[field] is None for item in items for field in fields)
    if case in ("viewer", "service"):
        api.scope.assert_not_awaited()
        assert secret.MARKER not in data
    else:
        assert data[secret.MARKER] == secret.hidden_marker(fields, api.scope.return_value)
        if case == "unavailable":
            assert data["costScope"]["status"] == secret.UNAVAILABLE


def _request(**changes):
    return SimpleNamespace(**{"guided": True, "analysis_subject": None, "period_type": "all",
                              "include_optional": False, **changes})


def _frame():
    return pd.DataFrame([
        ["2026-01-01", "A", "甲", "kg", 10, 0.1],
        ["2026-01-02", "A", "甲", "kg", 5, 0.2],
        ["2026-03-01", "B", "乙", "kg", 20, 40],
        ["2026-02-01", "C", "丙", "盒", 0, 0],
    ], columns=["日期", "产品ID", "产品", "单位", "产量", "总成本"])


def _candidates(frame, can_price=True, **changes):
    return factory_candidates(Dataset(frame, SOURCE, currency="CNY"), _request(**changes), can_price)


def test_stacked_cost_top_15_sorted_by_total_and_aligned():
    frame = pd.DataFrame([{"产品": f"P{i}", "总成本": i + 6, "材料成本": i, "人工成本": 3,
                           "设备成本": 2, "其他成本": 1} for i in range(17)])
    charts, _ = _candidates(frame, guided=False)
    chart, = [c for c in charts if c["id"] == "cost.by-product:bar_horizontal"]
    assert (chart["title"], chart["unit"], chart["domain"]) == ("各产品生产成本构成", "元", "成本")
    option = chart["chart"]["echartsOption"]
    assert option["yAxis"]["data"] == [f"P{i}" for i in range(16, 1, -1)]
    assert [s["name"] for s in option["series"]] == ["材料成本", "人工成本", "设备成本", "其他成本"]
    assert all(s["type"] == "bar" and s["stack"] == "总成本" for s in option["series"])
    assert option["series"][0]["data"] == list(range(16, 1, -1))
    assert [sum(parts) for parts in zip(*(s["data"] for s in option["series"]))] == [
        r["value"] for r in chart["tableData"]]
    assert "15" in chart["kpis"][0]["label"]


def test_total_bars_and_month_trends_reach_recommendations():
    charts, _ = build([Dataset(_frame(), SOURCE, currency="CNY")], _request(), True)
    bars, = [c for c in charts if "cost.by-product" in c["id"]]
    assert bars["title"] == "各产品生产总成本"
    series, = bars["chart"]["echartsOption"]["series"]
    assert "stack" not in series and series["data"] == [40, 0.3, 0]
    cost, = [c for c in charts if cross.PRODUCT_COST in c["id"]]
    assert cost["unit"] == "元" and cost["domain"] == "成本"
    option = cost["chart"]["echartsOption"]
    assert option["xAxis"]["data"] == ["2026-01", "2026-02", "2026-03"]
    assert {s["name"]: s["data"] for s in option["series"]} == {
        "甲": [0.3, None, None], "乙": [None, None, 40], "丙": [None, 0, None]}
    outputs = [c for c in charts if cross.PRODUCTION_OUTPUT in c["id"]]
    assert len(outputs) == 2 and {c["analysis"]["sourceQuantityUnit"] for c in outputs} == {"kg", "盒"}


def test_no_amount_access_keeps_output_by_unit_and_month():
    charts, gaps = _candidates(_frame(), False)
    assert not any(c["id"].startswith("cost.") for c in charts)
    assert {"cost.by-product", cross.PRODUCT_COST} <= {g["id"] for g in gaps if g.get("permission") == "amount"}
    output = {c["unit"]: c for c in charts if c["id"].startswith(cross.PRODUCTION_OUTPUT)}
    assert output.keys() == {"kg", "盒"}
    assert output["kg"]["id"] == "production.product-output-trend@kg:line"
    lines = output["kg"]["chart"]["echartsOption"]["series"]
    assert {s["name"]: s["data"] for s in lines} == {"甲": [15, None, None], "乙": [None, None, 20]}
    assert all(not s["connectNulls"] for s in lines)
    assert output["盒"]["chart"]["echartsOption"]["series"][0]["data"] == [0]


@pytest.mark.parametrize("change", ["negative", "missing", "infinite", "offset", "single"])
def test_invalid_cost_bars_report_gap(change):
    frame = _frame().assign(材料成本=lambda df: df["总成本"], 人工成本=0, 设备成本=0, 其他成本=0)
    if change == "offset":
        frame.loc[[0, 1], "材料成本"] = [0.2, 0.1]  # still reconciles across the product
    elif change == "single":
        frame = frame.iloc[:2]
    else:
        frame.loc[0, "总成本"] = {"negative": -1, "missing": None, "infinite": float("inf")}[change]
    charts, gaps = _candidates(frame)
    assert not any("cost.by-product" in c["id"] for c in charts)
    assert any(g["id"] == "cost.by-product" for g in gaps)


@pytest.mark.parametrize("kwargs", [{"guided": False}, {"analysis_subject": "id:A"}])
def test_month_views_require_cross_product_request(kwargs):
    request = _request(**kwargs)
    assert cross.production_product_month(_frame(), request, SOURCE) == ([], [])
    assert cross.cost_product_month(_frame(), request, SOURCE, False) == ([], [])


def test_duplicate_names_period_and_chart_bounds():
    frame = _frame()
    frame["产品"] = "同名"
    request = _request(period_type="month_range", year=2026, start_month=1, end_month=2)
    charts, gaps = cross.cost_product_month(frame, request, SOURCE, True)
    assert not gaps
    lines = charts[0]["chart"]["echartsOption"]["series"]
    assert {s["name"]: s["data"] for s in lines} == {"同名 · A": [0.3, None], "同名 · C": [None, 0]}
    frame.loc[0, "日期"] = "2010-01-01"
    charts, gaps = cross.cost_product_month(frame, _request(), SOURCE, True)
    assert not charts and gaps[0]["id"] == cross.PRODUCT_COST


def test_sparse_month_matrix_still_obeys_cell_limit():
    frame = pd.DataFrame([{"日期": f"2026-{month:02d}-01", "产品": f"P{month}", "产量": 1,
                           "单位": "kg", "总成本": 2} for month in range(1, 12)])
    for charts, gaps in [cross.production_product_month(frame, _request(), SOURCE),
                         cross.cost_product_month(frame, _request(), SOURCE, True)]:
        assert not charts and "上限" in gaps[0]["missing"][0]


def test_unexpected_gold_product_is_checked_but_never_added(api):
    api.query.side_effect = None
    api.query.return_value = (api.rows, None)
    data = api.get(productTypeIds="A")
    assert api.scope.await_args.args[2] == ["A", "B"]
    assert data["summary"]["batchCount"] == 1 and data["summary"]["totalCost"] == 12
    assert data["summary"]["quantityByUnit"] == {"kg": 10}


def test_no_rows_keeps_selected_ids_and_query_failure_is_explicit(api):
    data = api.get(productTypeIds="Z")
    assert data == {"productTypeIds": ["Z"], "productTypeId": "Z", "rows": [], "summary": {}}
    api.query.side_effect = None
    api.query.return_value = (None, "query failed")
    response = api.client.get("/api/smartbi/factory/cost-structure", params={"productTypeId": "A"})
    assert response.json() == {"success": False, "data": None, "message": "query failed"}
