"""Exercise explorer contracts with isolated facts, authority, and model transport."""
import json
from datetime import date
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from smartbi.api import factory_chart_explorer as api
from smartbi.services.external_production import ExternalCost, ExternalProduction
from smartbi.services.factory_charts import cost_scope, explorer_ai as ai, explorer_engine as engine
from smartbi.services.factory_charts.explorer_catalog import (
    COST,
    NATIVE,
    OTHERS_KEY,
    PRICE,
    REPORT,
    deep_merge_patch,
    label,
    semantic_catalog,
    validate_spec,
)

FINANCE = "finance_manager"
VIEW = "viewer"
DAY = "2026-10-07"
BASE = "/api/smartbi/factory/explorer"
FACTS = [
    dict(
        stat_date=DAY,
        product_type_id="A",
        product_name="Pie",
        batch_number="1",
        unit="kg",
        planned_qty=20,
        actual_qty=10,
        good_qty=5,
        total_cost=Decimal("30"),
        material_cost=15,
        labor_cost=8,
        equipment_cost=2,
        other_cost=5,
        yield_rate=12345,
    ),
    dict(
        stat_date=DAY,
        product_type_id="B",
        product_name="Pie",
        batch_number="2",
        unit="kg",
        planned_qty=100,
        actual_qty=90,
        good_qty=90,
        total_cost=Decimal("90"),
        material_cost=70,
    ),
]
REPORTS = [
    dict(
        report_date=DAY, product_code="P1", process_name="Mix", good_qty=1, defect_qty=1, unit="g", report_count=2
    ),
    dict(
        report_date=DAY, product_code="P2", process_name="Pack", good_qty=8, defect_qty=0, unit="g", report_count=3
    ),
]
ORDERS = [
    dict(cost_date=DAY, product_code="P1", work_order_code="W1", output_unit="box", output_qty=10, total_cost=40),
    dict(cost_date=DAY, product_code="P2", work_order_code="W2", output_unit="box", output_qty=90, total_cost=90),
    dict(
        cost_date=DAY,
        product_code="P3",
        work_order_code="W3",
        output_unit="box",
        output_qty=70,
        cost_unreliable=True,
        total_cost=999,
        other_cost=998,
        raw_total_cost=999,
        unreliable_lines=[{"price": 999}],
    ),
]


@pytest.fixture(autouse=True)
def deps(monkeypatch):
    mocks = SimpleNamespace(
        scope=AsyncMock(return_value=cost_scope.CostScope(cost_scope.FULL)),
        external=AsyncMock(return_value=False),
        native=AsyncMock(return_value=FACTS),
        production=AsyncMock(return_value=ExternalProduction(None, REPORTS)),
        cost=AsyncMock(return_value=ExternalCost({}, ORDERS, [])),
        llm=AsyncMock(return_value=""),
        role=VIEW,
    )
    monkeypatch.setattr(cost_scope, "resolve_cost_scope", mocks.scope)
    monkeypatch.setattr(engine, "has_configured_blacklake", mocks.external)
    monkeypatch.setattr(engine, "load_external_production", mocks.production)
    monkeypatch.setattr(engine, "load_external_cost", mocks.cost)
    monkeypatch.setattr(ai.llm_client, "call_llm", mocks.llm)
    return mocks


def spec(*metrics, dataset=NATIVE, x="date", **opts):
    return dict(dataset=dataset, x={"dimension": x}, y=[{"metric": m} for m in metrics], **opts)


async def query(s, rows=FACTS, role=FINANCE, locale="en-US", *, compare_rows=None):
    return await engine.execute_explorer_query(
        "F", None, s, role, locale, rows_override=rows, compare_rows_override=compare_rows
    )


async def drill(s, key, series=None, rows=FACTS, role=FINANCE, limit=100):
    return await engine.execute_explorer_drilldown(
        "F", None, s, key, series, role, "en-US", rows_override=rows, limit=limit
    )


def values(result):
    return [s["data"] for s in result["echartsOption"]["series"]]


async def catalog(deps, dataset=NATIVE, role=FINANCE, locale="en-US"):
    deps.external.return_value = dataset != NATIVE
    with pytest.MonkeyPatch.context() as mp:
        mp.setattr(engine, "_native", deps.native)
        return await engine.build_catalog_payload("F", None, None, dataset, role, locale, None)


@pytest.mark.parametrize("dataset", [NATIVE, REPORT, COST])
@pytest.mark.parametrize("locale", ["zh-CN", "en-US", "it-IT"])
async def test_catalog_presets_and_source(deps, dataset, locale):
    c = await catalog(deps, dataset, locale=locale)
    assert [d["id"] for d in c["datasets"]] == ([NATIVE] if dataset == NATIVE else [REPORT, COST])
    assert len(c["presets"]) == 4 and c["defaultSpec"] == c["presets"][0]["spec"]
    assert all(m["label"] for m in c["metrics"])
    if dataset == REPORT:
        assert c["processes"] == ["Mix", "Pack"]
        assert c["units"] == [{"unit": "g", "rowCount": 2}]
        assert c["products"][0]["code"] == "P1"
    for preset in c["presets"]:
        result = await query(preset["spec"], {NATIVE: FACTS, REPORT: REPORTS, COST: ORDERS}[dataset])
        assert result["status"] == "ok"
        assert result["echartsOption"]["grid"]["containLabel"]
    if dataset != NATIVE:
        (deps.cost if dataset == COST else deps.production).assert_awaited_once_with(
            "F", None, None, configured_source=True
        )
        deps.native.assert_not_awaited()


async def test_product_catalog_ranks_before_capping_and_breaks_ties(deps):
    rows = [dict(FACTS[0], product_type_id=f"P{i:03}", product_name="Pie") for i in reversed(range(500))]
    deps.native.return_value = rows + [rows[0]] * 2 + [
        dict(FACTS[0], product_type_id="Z", product_name="Apple"),
        dict(FACTS[0], product_type_id=None),
    ]
    products = (await catalog(deps))["products"]
    assert len(products) == 500
    assert products[:3] == [
        {"code": "P499", "name": "Pie", "rowCount": 3},
        {"code": "Z", "name": "Apple", "rowCount": 1},
        {"code": "P000", "name": "Pie", "rowCount": 1},
    ]
    assert products[-1]["code"] == "P497"


async def test_no_cross_mode_read(deps):
    deps.external.return_value = True
    assert (await query(spec("actual_qty"), None))["status"] == "invalid"
    deps.external.return_value = False
    assert (await query(spec("good_qty", dataset=REPORT), None))["status"] == "invalid"
    deps.production.assert_not_awaited()


async def test_native_transaction_and_rls(monkeypatch):
    from smartbi import config

    pool, conn = MagicMock(), MagicMock()
    pool.acquire.return_value.__aenter__.return_value = conn
    conn.execute = AsyncMock()
    conn.fetch = AsyncMock(return_value=FACTS)
    monkeypatch.setattr(config, "get_pg_pool", AsyncMock(return_value=pool))
    assert values(await query(spec("actual_qty", filters={"startDate": DAY}), None)) == [[100]]
    conn.transaction.assert_called_once_with(readonly=True)
    conn.execute.assert_awaited_once_with("SELECT set_config('app.factory_id', $1, true)", "F")
    sql, tenant, start, end = conn.fetch.await_args.args
    assert "fact_production_batch" in sql and "yield_rate" not in sql and "factory_id = $1" in sql
    assert (tenant, start, end) == ("F", date.fromisoformat(DAY), None)


async def test_native_weighted_pairs_and_zero_denominator():
    rows = FACTS + [dict(FACTS[0], actual_qty=None, good_qty=999, planned_qty=100)]
    assert values(await query(spec("weighted_yield_rate", "plan_achievement_rate"), rows)) == [[95], [83.3333]]
    assert values(await query(spec("weighted_yield_rate", "unit_cost"), [dict(FACTS[0], actual_qty=0)])) == [
        [None],
        [None],
    ]


async def test_external_weighted_ratios():
    result = await query(spec("weighted_yield_rate", "defect_rate", "total_output_qty", dataset=REPORT), REPORTS)
    assert values(result) == [[90], [10], [10]]
    assert values(await query(spec("report_count", dataset=REPORT), REPORTS)) == [[5]]


async def test_nulls_preserved():
    rows = [dict(FACTS[0], total_cost=None, good_qty=None), FACTS[1]]
    assert values(await query(spec("unit_cost", "total_cost", "good_qty", x="product"), rows)) == [
        [None, 1],
        [None, 90],
        [None, 90],
    ]
    assert values(await query(spec("unit_cost"), rows)) == [[1]]
    assert values(await query(spec("total_cost", "unit_cost"), [dict(FACTS[1], total_cost=0)])) == [[0], [0]]
    assert values(await query(spec("unit_cost"), FACTS)) == [[1.2]]


async def test_unreliable_excluded_but_output_preserved():
    result = await query(spec("unit_cost", "other_cost", "output_qty", dataset=COST), ORDERS)
    assert values(result) == [[1.3], [None], [170]]
    result = await query(
        spec("total_cost", "work_order_count", dataset=COST, filters={"onlyCosted": True}), ORDERS
    )
    assert values(result) == [[130], [2]]
    details = await drill(spec("output_qty", dataset=COST), DAY, rows=ORDERS)
    last = details["rows"][-1]
    assert last["costUnreliable"] is True and last["otherCost"] is None
    assert "999" not in json.dumps(details) and "unreliableLines" not in last


@pytest.mark.parametrize("locale", ["zh-CN", "en-US", "it-IT"])
async def test_unit_actions_are_executable(locale):
    rows = [*FACTS, dict(FACTS[0], unit="盒"), dict(FACTS[1], unit=" ")]
    s = spec("actual_qty")
    result = await query(s, rows, locale=locale)
    assert result["status"] == "needs_action" and result["code"] == "MIXED_UNITS"
    assert result["message"] == label("mixed", locale)
    actions = result["suggestedActions"]
    assert actions[0]["patch"] == {"filters": {"unit": "kg"}}
    assert actions[-1]["id"] == "split-unit"
    for action in actions:
        assert (await query(deep_merge_patch(s, action["patch"]), rows))["status"] == "ok"
    assert values(await query(spec("actual_qty", x="unit"), rows)) == [[90, 100, 10]]
    assert values(await query(spec("batch_count"), rows)) == [[4]]


async def test_blank_unit_and_action_bound():
    assert (await query(spec("good_qty"), [dict(FACTS[0], unit=None)]))["code"] == "MIXED_UNITS"
    rows = [dict(FACTS[0], unit=str(i)) for i in range(10)]
    assert len((await query(spec("good_qty"), rows))["suggestedActions"]) == 6
    warning = await query(spec("good_qty", "actual_qty", chartType="scatter"), rows[:2])
    assert len(warning["suggestedActions"]) == 2


@pytest.mark.parametrize("chart,days,products", [("line", 1, 9), ("bar", 11, 10), ("heatmap", 10, 11)])
async def test_visual_guard(chart, days, products):
    rows = [dict(FACTS[0], stat_date=f"2026-01-{i+1:02}", product_type_id=str(i % products)) for i in range(days)]
    rows += [dict(rows[0], product_type_id=str(p)) for p in range(products)]
    s = spec("actual_qty", seriesBy="product", chartType=chart)
    result = await query(s, rows)
    assert result["code"] == "TOO_MANY_SERIES" and result["suggestedActions"]
    assert (await query(deep_merge_patch(s, result["suggestedActions"][-1]["patch"]), rows))["status"] == "ok"


async def test_sparse_heatmap_boundary_and_raw_keys():
    rows = [dict(FACTS[0], stat_date=f"2026-01-{i+1:02}", product_type_id=str(i)) for i in range(10)]
    result = await query(spec("actual_qty", seriesBy="product", chartType="heatmap"), rows)
    assert len(values(result)[0]) == 10 and result["echartsOption"]["visualMap"]["min"] == 10
    assert result["seriesKeys"] == [str(i) for i in range(10)]
    assert result["xKeys"][0] == "2026-01-01"


async def test_combo_axes():
    option = (await query(spec("actual_qty", "weighted_yield_rate", chartType="combo")))["echartsOption"]
    assert option["yAxis"][1]["name"] == "%"
    bar, line = option["series"]
    assert bar["type"] == "bar" and bar["yAxisIndex"] == 0
    assert line["type"] == "line" and line["yAxisIndex"] == 1 and line["connectNulls"] is False


async def test_scatter_sort_top_and_drill():
    result = await query(
        spec(
            "actual_qty",
            "good_qty",
            "batch_count",
            x="product",
            chartType="scatter",
            sort={"by": "actual_qty", "order": "desc"},
            topN=1,
        )
    )
    (point,) = values(result)[0]
    assert result["xKeys"] == ["B"] and point["xValue"] == "B"
    assert point["value"] == [90, 90, 1] and point["symbolSize"] > 0 and point["name"] == "Pie"


async def test_cost_components():
    s = spec("total_cost", seriesBy="cost_component", chartType="stacked_bar")
    result = await query(s)
    assert values(result) == [[85], [8], [2], [5]]
    assert len({s["itemStyle"]["color"] for s in result["echartsOption"]["series"]}) == 4
    assert {s["stack"] for s in result["echartsOption"]["series"]} == {"total_cost"}
    assert (await drill(s, DAY, "labor_cost"))["totalCount"] == 1


async def test_drill_matches_grain_series_and_recomputes_yield():
    s = spec("good_qty", seriesBy="product")
    s["x"]["timeGrain"] = "month"
    result = await drill(s, "2026-10", "A", FACTS * 120, limit=200)
    assert result["truncated"] and result["totalCount"] == 120 and len(result["rows"]) == 100
    assert {r["yieldRate"] for r in result["rows"]} == {50}
    assert {r["batchNumber"] for r in result["rows"]} == {"1"}
    assert len((await drill(s, "2026-10", "A", FACTS * 3, limit=2))["rows"]) == 2


async def test_process_filter_and_drill():
    s = spec(
        "report_count",
        dataset=REPORT,
        x="process",
        seriesBy="product",
        filters={"productTypeIds": ["P2"], "processNames": ["Pack"], "endDate": DAY},
    )
    assert values(await query(s, REPORTS)) == [[3]]
    assert (await drill(s, "Pack", "P2", REPORTS))["rows"][0]["reportCount"] == 3
    assert not (await drill(s, "Mix", "P1", REPORTS))["rows"]


async def test_exclusions_override_includes_in_query_and_drill():
    rows = [*REPORTS, dict(REPORTS[0], process_name="Pack"), dict(REPORTS[1], product_code="P3")]
    filters = dict(
        productTypeIds=["P1", "P2"], processNames=["Mix", "Pack"],
        excludeProductTypeIds=["P2"], excludeProcessNames=["Mix"],
    )
    s = spec("report_count", dataset=REPORT, filters=filters)
    assert values(await query(s, rows)) == [[2]]
    (row,) = (await drill(s, DAY, rows=rows))["rows"]
    assert (row["productCode"], row["processName"]) == ("P1", "Pack")


@pytest.mark.parametrize("dataset,rows", [(NATIVE, FACTS), (COST, ORDERS)])
async def test_process_exclusions_only_apply_to_reports(dataset, rows):
    s = spec("total_cost", dataset=dataset, filters={"excludeProcessNames": ["Mix"]})
    assert (await query(s, rows))["status"] == "invalid"
    assert (await drill(s, DAY, rows=rows))["status"] == "invalid"


async def test_others_reaggregates_weighted_metrics_and_drills_by_metric_order():
    rows = [*FACTS, dict(FACTS[0], product_type_id="C", actual_qty=200, good_qty=180, total_cost=400)]
    s = spec(
        "actual_qty", "weighted_yield_rate", "unit_cost", x="product", topN=1,
        includeOthers=True, sort={"by": "y", "order": "desc"},
    )
    result = await query(s, rows, locale="it-IT")
    assert result["xKeys"] == ["C", "__others__"]
    assert result["echartsOption"]["xAxis"]["data"][-1] == "Altri"
    assert values(result) == [[200, 100], [90, 95], [2, 1.2]]
    details = await drill(s, OTHERS_KEY, rows=rows)
    assert [r["productTypeId"] for r in details["rows"]] == ["A", "B"]
    assert (await query(dict(s, topN=3), rows))["xKeys"] == ["C", "B", "A"]


async def test_real_others_code_is_preserved_unless_drill_target_would_be_ambiguous():
    rows = [dict(FACTS[0], product_type_id=OTHERS_KEY)]
    s = spec("actual_qty", x="product", topN=1, includeOthers=True)
    result = await query(s, rows)
    assert result["echartsOption"]["xAxis"]["data"] == ["Pie"]
    assert (await drill(s, OTHERS_KEY, rows=rows))["totalCount"] == 1
    rows.append(FACTS[1])
    assert (await query(s, rows))["status"] == "invalid"
    assert (await drill(s, OTHERS_KEY, rows=rows))["status"] == "invalid"


async def test_others_cost_components_and_scoped_drill(deps):
    rows = [*FACTS, dict(FACTS[0], product_type_id="C")]
    s = spec(
        "total_cost", x="product", chartType="stacked_bar", seriesBy="cost_component",
        topN=1, includeOthers=True, sort={"by": "x", "order": "desc"},
    )
    assert values(await query(s, rows)) == [[15, 85], [8, 8], [2, 2], [5, 5]]
    details = await drill(s, OTHERS_KEY, "labor_cost", rows)
    assert [r["productTypeId"] for r in details["rows"]] == ["A"]
    deps.scope.return_value = cost_scope.CostScope(cost_scope.SCOPED, frozenset({"A"}))
    assert values(await query(s, rows)) == [[None, 15], [None, 8], [None, 2], [None, 5]]
    details = await drill(s, OTHERS_KEY, rows=rows)
    assert details["rows"][0]["totalCost"] == 30 and "totalCost" not in details["rows"][1]
    assert (await drill(s, OTHERS_KEY, rows=rows, role=VIEW))["status"] == "forbidden"


async def test_others_keeps_tail_only_series_and_limits_details():
    rows = [*REPORTS, dict(REPORTS[1], product_code="P3", process_name="Mix")]
    s = spec("good_qty", dataset=REPORT, x="product", seriesBy="process", topN=1, includeOthers=True)
    result = await query(s, rows)
    assert result["seriesKeys"] == ["Mix", "Pack"]
    assert values(result) == [[1, 8], [None, 8]]
    details = await drill(s, OTHERS_KEY, "Mix", rows * 105, limit=200)
    assert details["totalCount"] == 105 and details["truncated"] and len(details["rows"]) == 100
    assert {r["productCode"] for r in details["rows"]} == {"P3"}


async def test_others_counts_toward_cell_guard_and_rejects_mixed_sort():
    rows = [dict(FACTS[0], product_type_id=str(i), unit=str(i)) for i in range(51)]
    s = spec("actual_qty", x="product", seriesBy="unit", topN=1, includeOthers=True)
    assert (await query(s, rows))["code"] == "TOO_MANY_SERIES"
    s["sort"] = {"by": "y"}
    assert (await query(s, rows))["status"] == "invalid"
    assert (await drill(s, OTHERS_KEY, rows=rows))["status"] == "invalid"


@pytest.mark.parametrize(
    "s",
    [
        spec("actual_qty"),
        spec("actual_qty", "good_qty", chartType="scatter", x="product"),
        spec("actual_qty", chartType="heatmap", x="product", seriesBy="month"),
    ],
)
async def test_others_ignored_for_unsupported_axes_and_charts(s):
    rows = [FACTS[0], dict(FACTS[1], stat_date="2026-10-08")]
    s.update(topN=1, includeOthers=True)
    assert (await query(s, rows))["xKeys"] == [DAY if s["x"]["dimension"] == "date" else "A"]
    assert (await drill(s, OTHERS_KEY, rows=rows))["totalCount"] == 0


@pytest.mark.parametrize("chart", ["bar", "line", "combo"])
async def test_previous_period_aligns_sorted_buckets_and_uses_primary_metric(chart):
    s = spec(
        "actual_qty", "good_qty", chartType=chart, compareMode="previous_period",
        filters={"startDate": DAY, "endDate": "2026-10-09"},
    )
    rows = [FACTS[0], dict(FACTS[1], stat_date="2026-10-08"), dict(FACTS[0], stat_date="2026-10-09")]
    previous = [
        dict(FACTS[0], stat_date="2026-10-06"),
        dict(FACTS[0], stat_date="2026-10-04"),
        dict(FACTS[1], stat_date="2026-10-04"),
        FACTS[1],
    ]
    result = await query(s, rows, compare_rows=previous)
    assert result["comparison"] == dict(
        mode="previous_period", startDate="2026-10-04", endDate="2026-10-06",
        hasData=True, currentTotal=110, previousTotal=110, deltaPct=0,
        currentBuckets=3, previousBuckets=2,
    )
    option = result["echartsOption"]
    assert option["legend"] == {"type": "scroll"} and len(option["series"]) == 3
    assert option["series"][-1] == dict(
        name="Actual output (Prior period)", type="line", yAxisIndex=0, seriesValue=None,
        isComparison=True, lineStyle={"type": "dashed", "width": 2, "opacity": 0.78},
        itemStyle={"opacity": 0.78}, connectNulls=False, data=[100, 10, None],
    )


def test_yoy_route_shifts_leap_day_and_reuses_filters(client, deps):
    deps.native.return_value = [
        dict(FACTS[0], stat_date="2024-02-29"),
        dict(FACTS[0], stat_date="2023-02-28", actual_qty=6),
        dict(FACTS[1], stat_date="2023-02-28"),
    ]
    s = spec(
        "actual_qty", compareMode="yoy",
        filters=dict(startDate="2024-02-29", endDate="2024-02-29", excludeProductTypeIds=["B"]),
    )
    response = client.post(BASE + "/query", json={"spec": s}, headers={"Accept-Language": "en-US"})
    result = response.json()["data"]
    assert [call.args for call in deps.native.await_args_list] == [
        ("F", date(2024, 2, 29), date(2024, 2, 29)),
        ("F", date(2023, 2, 28), date(2023, 2, 28)),
    ]
    assert values(result) == [[10], [6]]
    assert result["echartsOption"]["series"][-1]["name"] == "Actual output (Prior year)"
    assert result["comparison"] == dict(
        mode="yoy", startDate="2023-02-28", endDate="2023-02-28",
        hasData=True, currentTotal=10, previousTotal=6, deltaPct=66.67,
        currentBuckets=1, previousBuckets=1,
    )


@pytest.mark.parametrize("previous", [[], [dict(FACTS[0], stat_date="2026-10-06", actual_qty=0)]])
async def test_no_percentage_for_empty_or_zero_baseline(previous):
    s = spec("actual_qty", compareMode="previous_period", filters=dict(startDate=DAY, endDate=DAY))
    result = await query(s, compare_rows=previous)
    baseline = 0 if previous else None
    assert values(result) == [[100], [baseline]]
    assert result["comparison"]["hasData"] is bool(previous)
    assert result["comparison"]["previousTotal"] == baseline
    assert result["comparison"]["deltaPct"] is None


async def test_comparison_totals_use_all_weighted_rows_even_with_top_n():
    s = spec(
        "weighted_yield_rate", compareMode="yoy", topN=1,
        filters=dict(startDate=DAY, endDate="2026-10-08"),
    )
    rows = [FACTS[0], dict(FACTS[1], stat_date="2026-10-08")]
    prior = [dict(FACTS[0], stat_date="2025-10-07"), dict(FACTS[1], stat_date="2025-10-08", good_qty=45)]
    result = await query(s, rows, compare_rows=prior)
    assert values(result) == [[50], [50]]
    assert result["comparison"]["currentTotal"] == 95
    assert result["comparison"]["previousTotal"] == 50
    assert result["comparison"]["deltaPct"] == 90
    mixed = await query(s, rows, compare_rows=[dict(prior[0], unit="box")])
    assert mixed["code"] == "MIXED_UNITS" and "comparison" not in mixed


async def test_comparison_rechecks_scope_only_costed_and_unit(deps):
    deps.scope.return_value = cost_scope.CostScope(cost_scope.SCOPED, frozenset({"A"}))
    s = spec(
        "total_cost", compareMode="previous_period",
        filters=dict(startDate=DAY, endDate=DAY, onlyCosted=True, unit="kg", productTypeIds=["A", "B"]),
    )
    prior = dict(FACTS[0], stat_date="2026-10-06", total_cost=20)
    previous = [prior, dict(prior, product_type_id="B"), dict(prior, unit="box"), dict(prior, total_cost=None)]
    assert (await query(s, role=VIEW, compare_rows=previous))["status"] == "forbidden"
    deps.scope.assert_not_awaited()
    result = await query(s, compare_rows=previous)
    assert deps.scope.await_count == 2
    assert values(result) == [[30], [20]] and result["comparison"]["deltaPct"] == 50
    assert values(await query(dict(s, y=[{"metric": "batch_count"}]), compare_rows=previous)) == [[1], [1]]
    deps.scope.side_effect = [cost_scope.CostScope(cost_scope.FULL), cost_scope.unavailable()]
    denied = await query(s, compare_rows=previous)
    assert denied["status"] == "forbidden" and "comparison" not in denied


async def test_comparison_requires_full_external_cost_access_even_for_output(deps):
    deps.scope.side_effect = [cost_scope.CostScope(cost_scope.FULL), cost_scope.CostScope(cost_scope.SCOPED)]
    s = spec("output_qty", dataset=COST, compareMode="yoy", filters=dict(startDate=DAY, endDate=DAY))
    result = await query(s, ORDERS, compare_rows=[dict(ORDERS[0], cost_date="2025-10-07")])
    assert result["status"] == "forbidden" and "echartsOption" not in result


async def test_report_comparison_reuses_include_and_exclude_lists():
    s = spec(
        "good_qty", dataset=REPORT, compareMode="yoy",
        filters=dict(
            startDate=DAY, endDate=DAY, productTypeIds=["P1", "P2"], processNames=["Mix", "Pack"],
            excludeProductTypeIds=["P2"], excludeProcessNames=["Pack"],
        ),
    )
    prior = dict(REPORTS[0], report_date="2025-10-07", good_qty=4)
    previous = [
        prior, dict(prior, product_code="P2"), dict(prior, product_code="P3"),
        dict(prior, process_name="Pack"), dict(prior, process_name="Bake"),
    ]
    assert values(await query(s, REPORTS, compare_rows=previous)) == [[1], [4]]


@pytest.mark.parametrize(
    "patch",
    [
        {"compareMode": "none"},
        {"seriesBy": "product"},
        {"x": {"dimension": "product"}},
        {"filters": {"endDate": None}},
        {"chartType": "stacked_bar"},
    ],
)
async def test_inactive_comparison_skips_second_read(deps, patch):
    s = spec("actual_qty", compareMode="yoy", filters=dict(startDate=DAY, endDate=DAY))
    result = await query(deep_merge_patch(s, patch), compare_rows=[])
    assert result["status"] == "ok" and "comparison" not in result
    deps.scope.assert_awaited_once()


async def test_denied_catalog_and_details(deps):
    c = await catalog(deps, role=VIEW)
    assert not c["canViewPrice"] and len(c["presets"]) == 3
    assert all(not m["requiresPrice"] for m in c["metrics"])
    assert not any(k in json.dumps(c) for k in PRICE)
    ext = await catalog(deps, REPORT, VIEW)
    assert [d["id"] for d in ext["datasets"]] == [REPORT]
    result = await drill(spec("actual_qty"), DAY, role=VIEW)
    assert all("cost" not in k.lower() for row in result["rows"] for k in row)
    assert not any("cost" in col["key"].lower() for col in result["columns"])
    deps.scope.assert_not_awaited()


@pytest.mark.parametrize(
    "s",
    [
        spec("total_cost"),
        spec("output_qty", dataset=COST),
        spec("actual_qty", filters={"onlyCosted": True}),
        spec("good_qty", seriesBy="cost_component"),
    ],
)
async def test_forbidden_before_load(s, deps):
    assert (await query(s, None, VIEW))["status"] == "forbidden"
    assert (await drill(s, DAY, role=VIEW))["status"] == "forbidden"
    deps.external.assert_not_awaited()


async def test_scoped_costs_rebuilt_from_raw_allowed_ids(deps):
    deps.scope.return_value = cost_scope.CostScope(cost_scope.SCOPED, frozenset({"A"}))
    rows = [*FACTS, dict(FACTS[0], product_type_id="A ", total_cost=8000)]
    result = await query(spec("total_cost", "unit_cost", "actual_qty"), rows)
    assert values(result) == [[30], [3], [110]]
    assert result["costScope"]["excludedProtectedProductCount"] == 2
    details = await drill(spec("actual_qty"), DAY, rows=rows)
    assert details["rows"][0]["totalCost"] == 30
    assert all("totalCost" not in r for r in details["rows"][1:])
    assert values(await query(spec("actual_qty", filters={"onlyCosted": True}), rows)) == [[10]]
    assert values(await query(spec("total_cost", filters={"productTypeIds": ["B"]}), rows)) == [[None]]


async def test_scope_failure_closed(deps):
    deps.scope.return_value = cost_scope.unavailable()
    assert (await query(spec("unit_cost")))["status"] == "forbidden"
    assert (await query(spec("good_qty")))["costScope"]["status"] == "UNAVAILABLE"
    assert not (await catalog(deps))["canViewPrice"]
    assert "totalCost" not in (await drill(spec("good_qty"), DAY))["rows"][0]


@pytest.mark.parametrize("status", [cost_scope.SCOPED, cost_scope.UNAVAILABLE])
async def test_external_cost_requires_full_scope(deps, status):
    deps.scope.return_value = cost_scope.CostScope(status, frozenset({"P1"}))
    assert (await query(spec("total_cost", dataset=COST), ORDERS))["status"] == "forbidden"
    assert (await drill(spec("output_qty", dataset=COST), DAY, rows=ORDERS))["status"] == "forbidden"
    assert len((await catalog(deps, REPORT))["datasets"]) == 1
    assert (await query(spec("output_qty", dataset=COST), []))["status"] == "forbidden"


@pytest.mark.parametrize(
    "metrics,split",
    [
        (["actual_qty", "total_cost"], "none"),
        (["total_cost", "material_cost"], "none"),
        (["weighted_yield_rate"], "product"),
        (["unit_cost"], "product"),
    ],
)
async def test_manual_and_ai_cannot_stack_incompatible_measures(deps, metrics, split):
    s = spec(*metrics, seriesBy=split)
    patch = {"chartType": "stacked_bar"}
    assert (await query(dict(s, **patch)))["status"] == "invalid"
    deps.llm.return_value = json.dumps(dict(patch=patch, summary="", unsupportedReason=None))
    edit = await ai.ai_edit_chart_spec(s, "edit", await catalog(deps), "en-US")
    assert edit["patch"] == {} and edit["unsupportedReason"]


async def test_disjoint_measures_and_same_metric_per_product_can_stack():
    output = await query(spec("good_qty", "defect_qty", dataset=REPORT, chartType="stacked_bar"), REPORTS)
    assert values(output) == [[9], [1]]
    assert len({s["stack"] for s in output["echartsOption"]["series"]}) == 1
    split = await query(spec("actual_qty", "total_cost", seriesBy="product", chartType="stacked_bar"))
    assert [s["stack"] for s in split["echartsOption"]["series"]] == ["actual_qty", "total_cost"] * 2


async def test_mixed_quantity_sort_can_split_without_stacking_units():
    rows = [FACTS[0], dict(FACTS[1], unit="case")]
    s = spec("actual_qty", sort={"by": "y", "order": "desc"}, chartType="stacked_bar")
    warning = await query(s, rows)
    split = deep_merge_patch(s, warning["suggestedActions"][-1]["patch"])
    result = await query(split, rows)
    assert values(result) == [[90], [10]]
    assert all("stack" not in series for series in result["echartsOption"]["series"])


async def test_selected_series_boundaries_and_null_line():
    rows = [dict(FACTS[0], product_type_id=str(i)) for i in range(8)]
    rows.append(dict(FACTS[0], stat_date="2026-10-08", product_type_id="1"))
    result = await query(spec("actual_qty", seriesBy="product", chartType="line"), rows)
    assert len(result["seriesKeys"]) == 8 and values(result)[0] == [10, None]
    assert values(result)[1] == [10, 10]


async def test_drill_and_chart_share_calendar_boundaries():
    rows = [dict(FACTS[0], stat_date="2026-01-01"), dict(FACTS[1], stat_date="2026-01-04")]
    s = spec("actual_qty")
    s["x"]["timeGrain"] = "week"
    result = await query(s, rows)
    assert result["xKeys"] == ["2025-12-29"]
    assert (await drill(s, result["xKeys"][0], rows=rows))["totalCount"] == 2


@pytest.mark.parametrize(
    "patch",
    [
        {"x": {"dimension": "process"}},
        {"x": {"timeGrain": "hour"}},
        {"topN": 0},
        {"includeOthers": 1},
        {"compareMode": "last_week"},
        {"filters": {"excludeProductTypeIds": [1]}},
        {"filters": {"excludeProcessNames": "Mix"}},
        {"y": []},
        {"y": [{"metric": "actual_qty"}] * 4},
        {"filters": {"processNames": ["x"]}},
        {"filters": {"endDate": DAY, "startDate": "2027-01-01"}},
        {"sql": "select 1"},
        {"chartType": "scatter"},
        {"chartType": "heatmap"},
        {"version": 2},
        {"filters": {"startDate": 0}},
    ],
)
def test_invalid_specs(patch):
    _, error = validate_spec(deep_merge_patch(spec("actual_qty"), patch), semantic_catalog(NATIVE, True, "it-IT"))
    assert error == label("invalid", "it-IT")


@pytest.mark.parametrize(
    "reply",
    [
        "",
        "not json",
        "[]",
        "null",
        '{"patch":[]}',
        '{"patch":{}}',
        '{"patch":{"sql":"bad"}}',
        '{"patch":{"y":[{"metric":"total_cost"}]}}',
        '{"patch":{"filters":{"unit":"lb"}}}',
        '{"patch":{"dataset":"external_cost"}}',
    ],
)
async def test_model_rejected(deps, reply):
    deps.llm.return_value = reply
    result = await ai.ai_edit_chart_spec(spec("good_qty"), "edit", await catalog(deps, role=VIEW), "en-US")
    assert result["patch"] == {} and result["summary"] == "" and result["unsupportedReason"]


@pytest.mark.parametrize("locale", ["zh-CN", "en-US", "it-IT"])
async def test_model_failure_and_authorized_prompt(deps, locale):
    deps.llm.side_effect = TimeoutError()
    c = await catalog(deps, role=VIEW, locale=locale)
    result = await ai.ai_edit_chart_spec(spec("actual_qty"), "edit", c, locale)
    assert result["unsupportedReason"] == label("ai", locale)
    args, kwargs = deps.llm.await_args
    assert kwargs["enable_thinking"] is False and kwargs["max_tokens"] == 800
    prompt = args[0] + kwargs["system_role"]
    assert locale in prompt and "actual_qty" in prompt and "kg" in prompt
    assert not any(key in prompt for key in (*PRICE, COST, "cost_component"))
    await ai.ai_edit_chart_spec(spec("total_cost"), "edit", c, locale)
    assert deps.llm.await_count == 1


@pytest.fixture
def client(deps, monkeypatch):
    monkeypatch.setattr(engine, "_native", deps.native)
    app = FastAPI()

    @app.middleware("http")
    async def identity(request, call_next):
        request.state.factory_id = "F"
        request.state.role = deps.role
        return await call_next(request)

    app.include_router(api.router, prefix="/api/smartbi")
    return TestClient(app)


@pytest.mark.parametrize(
    "path,body",
    [
        ("catalog", None),
        ("query", {"spec": spec("actual_qty")}),
        ("drilldown", {"spec": spec("actual_qty"), "xValue": DAY}),
        ("ai-edit", {"currentSpec": spec("actual_qty"), "instruction": "edit"}),
    ],
)
def test_routes_enforce_identity_before_read(client, deps, path, body):
    url = f"{BASE}/{path}"

    def send(factory):
        if body is None:
            return client.get(url, params={"factory_id": factory})
        return client.post(url, json=dict(body, factoryId=factory))

    assert send("foreign").status_code == 403
    deps.role = "unauthorized"
    assert send("F").status_code == 403
    deps.external.assert_not_awaited()
    deps.llm.assert_not_awaited()


def test_route_wiring_and_merged_ai_query(client, deps):
    main = (Path(__file__).parents[1] / "main.py").read_text(encoding="utf-8")
    assert 'app.include_router(factory_chart_explorer.router, prefix="/api/smartbi")' in main
    c = client.get(BASE + "/catalog", headers={"Accept-Language": "it-IT"}).json()["data"]
    assert c["datasets"][0]["label"] == "Lotti di produzione"
    original = spec("actual_qty", filters={"productTypeIds": ["A"]})
    patch = {"chartType": "line", "filters": {"unit": "kg"}}
    deps.llm.return_value = (
        "```json\n" + json.dumps(dict(patch=patch, summary="OK", unsupportedReason=None)) + "\n```"
    )
    response = client.post(
        BASE + "/ai-edit", json=dict(currentSpec=original, instruction="edit", locale="en-US")
    ).json()
    assert response["success"] and response["message"] == ""
    data = response["data"]
    assert data["patch"] == patch and data["summary"] == "OK" and values(data["result"]) == [[10]]
    assert data["result"]["resolvedSpec"]["filters"]["productTypeIds"] == ["A"]
    assert data["result"]["echartsOption"]["series"][0]["type"] == "line"
    q = client.post(BASE + "/query", json={"spec": original}).json()["data"]
    details = client.post(BASE + "/drilldown", json=dict(spec=original, xValue=q["xKeys"][0])).json()["data"]
    assert details["totalCount"] == 1 and details["rows"][0]["actualQty"] == 10


def test_unsupported_skips_execution(client, deps):
    deps.llm.return_value = json.dumps(dict(patch={}, summary="", unsupportedReason="Unavailable"))
    result = client.post(BASE + "/ai-edit", json=dict(currentSpec=spec("actual_qty"), instruction="edit")).json()
    assert result["data"]["unsupportedReason"] == "Unavailable" and result["data"]["result"] is None
    # One read for catalog and one read for current factSummary; no read for an unexecuted patch.
    assert deps.native.await_count == 2


def test_no_fake_data_on_database_failure(client, deps):
    deps.native.side_effect = RuntimeError("private")
    result = client.post(BASE + "/query", json={"spec": spec("actual_qty")}).json()
    assert not result["success"] and result["data"] is None and "private" not in result["message"]


async def test_ai_pro_options_repair_and_authorized_exclusions(deps):
    patch = dict(
        topN=2, includeOthers=True, compareMode="previous_period",
        filters=dict(excludeProductTypeIds=["P2"], excludeProcessNames=["Pack"]),
    )
    deps.llm.side_effect = [json.dumps({"patch": {"includeOthers": "true"}}), json.dumps({"patch": patch})]
    c = await catalog(deps, REPORT, VIEW)
    result = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT), "edit", c, "en-US")
    assert result["patch"] == patch and result["unsupportedReason"] is None
    first, retry = deps.llm.await_args_list
    for text in (first.kwargs["system_role"], json.loads(retry.args[0])["validationError"]):
        for key in ("includeOthers", "compareMode", "previous_period", "yoy",
                    "filters.excludeProductTypeIds", "filters.excludeProcessNames"):
            assert key in text


@pytest.mark.parametrize(
    "patch",
    [
        {"includeOthers": 1},
        {"compareMode": "monthly"},
        {"filters": {"excludeProductTypeIds": ["P1", "unlisted"]}},
        {"filters": {"excludeProcessNames": ["Mix", "unlisted"]}},
    ],
)
async def test_ai_pro_options_reject_invalid_or_unlisted_values(deps, patch):
    deps.llm.return_value = json.dumps({"patch": patch})
    c = await catalog(deps, REPORT, VIEW)
    result = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT), "edit", c, "en-US")
    assert result["patch"] == {} and result["unsupportedReason"] and deps.llm.await_count == 2


async def test_ai_normalizes_sort_direction_and_metric_alias(deps):
    c = await catalog(deps, role=VIEW)
    deps.llm.return_value = json.dumps({
        "patch": {"y": [{"metric": "good_qty"}], "sort": {"by": "metric", "direction": "desc"}},
        "summary": "Sorted by good quantity",
        "unsupportedReason": None,
    })
    result = await ai.ai_edit_chart_spec(spec("actual_qty"), "sort desc", c, "en-US")
    assert result["unsupportedReason"] is None
    assert result["patch"]["sort"] == {"by": "y", "order": "desc"}
    assert result["patch"]["y"] == [{"metric": "good_qty", "axis": "auto", "seriesType": "auto"}]
    assert deps.llm.await_count == 1


async def test_ai_resets_stale_sort_metric_when_y_changes(deps):
    c = await catalog(deps, role=VIEW)
    current = spec("actual_qty", sort={"by": "actual_qty", "order": "desc"})
    deps.llm.return_value = json.dumps({
        "patch": {"y": [{"metric": "good_qty"}]},
        "summary": "Switched to good quantity",
        "unsupportedReason": None,
    })
    result = await ai.ai_edit_chart_spec(current, "switch to good qty", c, "en-US")
    assert result["unsupportedReason"] is None
    assert result["patch"]["sort"] == {"by": "x", "order": "asc"}
    assert deps.llm.await_count == 1


async def test_ai_self_repairs_once_on_invalid_first_patch(deps):
    c = await catalog(deps, role=VIEW)
    deps.llm.side_effect = [
        json.dumps({"patch": {"chartType": "scatter"}, "summary": "bad", "unsupportedReason": None}),
        json.dumps({
            "patch": {"chartType": "scatter", "y": [{"metric": "actual_qty"}, {"metric": "good_qty"}]},
            "summary": "Fixed scatter",
            "unsupportedReason": None,
        }),
    ]
    result = await ai.ai_edit_chart_spec(spec("actual_qty"), "make scatter", c, "en-US")
    assert result["unsupportedReason"] is None
    assert result["summary"] == "Fixed scatter"
    assert result["patch"]["chartType"] == "scatter"
    assert deps.llm.await_count == 2
    retry_prompt = json.loads(deps.llm.await_args_list[1].args[0])
    assert "previousInvalidPatch" in retry_prompt and "validationError" in retry_prompt


async def test_ai_fails_honestly_after_two_invalid_attempts(deps):
    c = await catalog(deps, role=VIEW)
    bad = json.dumps({"patch": {"y": [{"metric": "total_cost"}]}, "summary": "nope", "unsupportedReason": None})
    deps.llm.side_effect = [bad, bad]
    result = await ai.ai_edit_chart_spec(spec("good_qty"), "show cost", c, "en-US")
    assert result["patch"] == {} and result["summary"] == "" and result["unsupportedReason"]
    assert deps.llm.await_count == 2


async def test_ai_normalizes_pro_nulls_misplaced_filters_and_dimension_transitions(deps):
    c = await catalog(deps, role=VIEW)
    current = spec("good_qty", x="date", compareMode="previous_period")
    deps.llm.return_value = json.dumps({
        "patch": {
            "x": {"dimension": "product", "timeGrain": None},
            "filters": {"includeOthers": True},
            "topN": 8,
            "compareMode": None,
        },
        "summary": "Switched to top 8 products plus others",
        "unsupportedReason": None,
    })
    res = await ai.ai_edit_chart_spec(current, "top 8 products with others", c, "en-US")
    assert res["unsupportedReason"] is None
    assert res["patch"]["includeOthers"] is True
    assert res["patch"]["compareMode"] == "none"
    assert "timeGrain" not in res["patch"]["x"]
    assert "includeOthers" not in res["patch"].get("filters", {})

    # Implicitly clears compareMode when leaving date axis without explicitly setting compareMode
    deps.llm.return_value = json.dumps({
        "patch": {"x": {"dimension": "product"}, "topN": 8, "includeOthers": True},
        "summary": "Top 8 products",
        "unsupportedReason": None,
    })
    res2 = await ai.ai_edit_chart_spec(current, "top 8 products", c, "en-US")
    assert res2["unsupportedReason"] is None
    assert res2["patch"]["compareMode"] == "none"

    # Implicitly clears includeOthers when returning to date axis
    prod_current = spec("good_qty", x="product", topN=8, includeOthers=True)
    deps.llm.return_value = json.dumps({
        "patch": {"x": {"dimension": "date"}, "includeOthers": None},
        "summary": "Back to date",
        "unsupportedReason": None,
    })
    res3 = await ai.ai_edit_chart_spec(prod_current, "by date", c, "en-US")
    assert res3["unsupportedReason"] is None
    assert res3["patch"]["includeOthers"] is False


async def test_too_many_top_patch_and_compare_buckets_and_ai_focus(deps):
    many = dict(spec("actual_qty", x="product", seriesBy="product", chartType="bar"))
    action = engine._too_many(many, 20, "zh-CN")["suggestedActions"][0]
    assert action["patch"]["sort"] == {"by": "y", "order": "desc"}
    unit_split = dict(spec("actual_qty", x="product", seriesBy="unit", chartType="bar"))
    unit_action = engine._too_many(unit_split, 20, "zh-CN")["suggestedActions"][0]
    assert "sort" not in unit_action["patch"]

    cmp_spec = spec(
        "actual_qty", x="date", compareMode="previous_period",
        filters={"startDate": "2026-10-07", "endDate": "2026-10-08"},
    )
    res = await query(cmp_spec, rows=FACTS, compare_rows=[dict(FACTS[0], stat_date="2026-10-06")])
    assert res["comparison"]["currentBuckets"] == 1
    assert res["comparison"]["previousBuckets"] == 1

    c = await catalog(deps, role=VIEW)
    deps.llm.return_value = json.dumps({
        "patch": {"x": {"dimension": "product"}, "topN": 8},
        "summary": "Top 8",
        "unsupportedReason": None,
        "focus": "low",
    })
    edited = await ai.ai_edit_chart_spec(spec("good_qty", x="date"), "top 8 products", c, "en-US")
    assert edited["patch"]["sort"] == {"by": "y", "order": "desc"}
    assert edited["focus"] == "low"

    deps.llm.return_value = json.dumps({
        "patch": {"topN": 5},
        "summary": "Top 5",
        "unsupportedReason": None,
        "focus": "invalid_target",
    })
    edited2 = await ai.ai_edit_chart_spec(spec("good_qty", x="product"), "top 5", c, "en-US")
    assert edited2["focus"] == "peak"


async def test_ai_product_name_recovery_and_catalog_prompt(deps):
    c = await catalog(deps, REPORT, VIEW)
    c["products"] = [
        {"code": "P-01", "name": "叮咚猪蹄（修毛）", "rowCount": 12},
        {"code": "P-02", "name": "叮咚牛肋条250g", "rowCount": 8},
    ]
    deps.llm.return_value = json.dumps({
        "patch": {
            "filters": {
                "productTypeIds": ["叮咚牛肋条250g"],
                "excludeProductTypeIds": ["猪蹄"],
            }
        },
        "summary": "Filtered by Chinese product names",
        "unsupportedReason": None,
    })
    res = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT, x="product"), "filter", c, "zh-CN")
    assert res["unsupportedReason"] is None
    assert res["patch"]["filters"]["productTypeIds"] == ["P-02"]
    assert res["patch"]["filters"]["excludeProductTypeIds"] == ["P-01"]
    assert "叮咚猪蹄（修毛）" in deps.llm.await_args.kwargs["system_role"]
    assert "P-01" in deps.llm.await_args.kwargs["system_role"]


async def test_ai_history_cap_answer_mode_and_view_patch(deps):
    c = await catalog(deps, REPORT, VIEW)
    long_history = [
        {"role": "user" if i % 2 == 0 else "assistant", "text": f"turn-{i}"}
        for i in range(10)
    ]
    fact_summary = {
        "chartType": "bar",
        "xDimension": "product",
        "primaryMetric": "good_qty",
        "unit": "KG",
        "bucketCount": 3,
        "total": 1000.0,
        "average": 333.33,
        "topItems": [{"key": "P1", "label": "猪蹄", "value": 600.0}],
        "bottomItems": [{"key": "P2", "label": "猪舌", "value": 100.0}],
        "othersValue": None,
        "comparison": None,
    }
    deps.llm.return_value = json.dumps({
        "mode": "answer",
        "patch": {},
        "viewPatch": {},
        "summary": "猪蹄最高，为 600 KG。",
        "unsupportedReason": None,
        "focus": "peak",
        "focusKey": "P1",
    })
    ans = await ai.ai_edit_chart_spec(
        spec("good_qty", dataset=REPORT, x="product"),
        "谁最高？",
        c,
        "zh-CN",
        history=long_history,
        view_options={"horizontal": False},
        fact_summary=fact_summary,
    )
    assert ans["mode"] == "answer" and ans["patch"] == {} and ans["viewPatch"] == {}
    assert ans["focus"] == "peak" and ans["focusKey"] == "P1"
    sent = json.loads(deps.llm.await_args.args[0])
    assert len(sent["recentHistory"]) == 6
    assert sent["recentHistory"][0]["text"] == "turn-4"
    assert sent["currentViewOptions"] == {"horizontal": False}
    assert sent["factSummary"]["total"] == 1000.0

    # Invalid focusKey not in factSummary is cleared cleanly in answer mode
    deps.llm.return_value = json.dumps({
        "mode": "answer",
        "summary": "Ok",
        "unsupportedReason": None,
        "focusKey": "NON_EXISTENT",
    })
    ans2 = await ai.ai_edit_chart_spec(
        spec("good_qty", dataset=REPORT, x="product"), "why", c, "zh-CN", fact_summary=fact_summary
    )
    assert ans2["focusKey"] is None

    # Visual-only edit coerces chartType when percentStack/horizontal requires it, and strips unknown/invalid keys
    deps.llm.return_value = json.dumps({
        "mode": "edit",
        "patch": {},
        "viewPatch": {
            "horizontal": True,
            "showDataLabels": True,
            "showMeanLine": "yes",
            "percentStack": True,
            "targetLine": 10000,
            "targetLabel": "  目标线  ",
            "evil": 123,
        },
        "summary": "Switched to horizontal with target line",
        "unsupportedReason": None,
    })
    vis = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT, x="product"), "horizontal", c, "en-US")
    assert vis["mode"] == "edit" and vis["patch"] == {"chartType": "stacked_bar"} and vis["unsupportedReason"] is None
    assert vis["viewPatch"] == {
        "horizontal": True,
        "showDataLabels": True,
        "percentStack": True,
        "targetLine": 10000.0,
        "targetLabel": "目标线",
    }

    # Horizontal viewPatch on single-metric combo coerces chartType to bar
    deps.llm.return_value = json.dumps({
        "mode": "edit",
        "patch": {},
        "viewPatch": {"horizontal": True, "showDataLabels": True},
        "summary": "Horizontal bar",
        "unsupportedReason": None,
    })
    h_combo = await ai.ai_edit_chart_spec(
        spec("good_qty", dataset=REPORT, x="product", chartType="combo"), "horizontal", c, "en-US"
    )
    assert h_combo["patch"] == {"chartType": "bar"}
    assert h_combo["unsupportedReason"] is None

    # Combined spec patch + viewPatch
    deps.llm.return_value = json.dumps({
        "mode": "edit",
        "patch": {"topN": 8},
        "viewPatch": {"horizontal": True},
        "summary": "Top 8 horizontal",
        "unsupportedReason": None,
    })
    both = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT, x="product"), "top 8 horiz", c, "en-US")
    assert both["patch"]["topN"] == 8
    assert both["viewPatch"] == {"horizontal": True}


async def test_ai_cross_dataset_switch_and_authorization(deps):
    report_cat = await catalog(deps, REPORT, FINANCE)
    report_cat["datasets"] = [
        {"id": REPORT, "label": "黑湖报工"},
        {"id": COST, "label": "黑湖工单成本"},
    ]
    cost_cat = await catalog(deps, COST, FINANCE)
    cost_cat["datasets"] = report_cat["datasets"]
    current = spec("good_qty", dataset=REPORT, x="product", filters={"processNames": ["Mix"]})

    deps.llm.return_value = json.dumps({
        "mode": "edit",
        "patch": {
            "dataset": COST,
            "seriesBy": "cost_component",
            "y": [{"metric": "total_cost"}],
        },
        "viewPatch": {"percentStack": True},
        "summary": "Switched to cost dataset",
        "unsupportedReason": None,
    })
    switched = await ai.ai_edit_chart_spec(
        current, "show cost breakdown", report_cat, "en-US", alt_catalogs={COST: cost_cat}
    )
    assert switched["unsupportedReason"] is None
    assert switched["patch"]["dataset"] == COST
    assert switched["patch"]["chartType"] == "stacked_bar"
    assert switched["patch"]["filters"]["processNames"] == []
    assert switched["viewPatch"] == {"percentStack": True}

    # Unauthorized dataset switch fails honestly after retry
    report_cat_only = await catalog(deps, REPORT, VIEW)
    deps.llm.side_effect = [
        json.dumps({"patch": {"dataset": COST, "y": [{"metric": "total_cost"}]}}),
        json.dumps({"patch": {"dataset": COST, "y": [{"metric": "total_cost"}]}}),
    ]
    denied = await ai.ai_edit_chart_spec(spec("good_qty", dataset=REPORT), "show cost", report_cat_only, "en-US")
    assert denied["patch"] == {} and denied["unsupportedReason"]


def test_build_fact_summary_category_and_scatter():
    cat_meta = {
        "metrics": [
            {"id": "good_qty", "unit": "", "unitSensitive": True},
            {"id": "weighted_yield_rate", "unit": "%", "unitSensitive": False},
        ]
    }
    cat_res = {
        "status": "ok",
        "resolvedSpec": spec("good_qty", x="product", filters={"unit": "KG"}),
        "xKeys": ["P1", "P2", "P3", "__others__"],
        "echartsOption": {
            "xAxis": {"type": "category", "data": ["猪蹄", "牛腱", "猪舌", "其他"]},
            "series": [
                {"name": "良品数", "type": "bar", "data": [600, 300, 100, 200]},
                {"name": "上期", "type": "line", "isComparison": True, "data": [500, 250, 90, 180]},
            ],
        },
        "comparison": {"deltaPct": 15.0},
    }
    summary = ai.build_fact_summary(cat_res, cat_res["resolvedSpec"], cat_meta)
    assert summary["total"] == 1200.0
    assert summary["average"] == 333.33
    assert summary["othersValue"] == 200.0
    assert summary["topItems"][0] == {"key": "P1", "label": "猪蹄", "value": 600.0}
    assert summary["bottomItems"][0] == {"key": "P3", "label": "猪舌", "value": 100.0}
    assert summary["comparison"] == {"deltaPct": 15.0}

    scatter_res = {
        "status": "ok",
        "resolvedSpec": spec("good_qty", "weighted_yield_rate", x="product", chartType="scatter"),
        "echartsOption": {
            "series": [{
                "type": "scatter",
                "data": [
                    {"name": "A", "xValue": "PA", "value": [100, 95]},
                    {"name": "B", "xValue": "PB", "value": [400, 82]},
                ],
            }],
        },
    }
    ssum = ai.build_fact_summary(scatter_res, scatter_res["resolvedSpec"], cat_meta)
    assert ssum["chartType"] == "scatter"
    assert ssum["bucketCount"] == 2
    assert ssum["topItems"][0]["key"] == "PB"
    assert ssum["bottomItems"][0]["key"] == "PB"


async def test_execute_explorer_explain_orthogonal_drivers_and_privacy(deps):
    rows = [
        dict(FACTS[0], stat_date="2026-10-07", product_type_id="P1", product_name="猪蹄", actual_qty=60, total_cost=Decimal("600"), material_cost=450, labor_cost=150),
        dict(FACTS[0], stat_date="2026-10-07", product_type_id="P2", product_name="牛腱", actual_qty=20, total_cost=Decimal("200"), material_cost=150, labor_cost=50),
        dict(FACTS[0], stat_date="2026-10-08", product_type_id="P1", product_name="猪蹄", actual_qty=20, total_cost=Decimal("200"), material_cost=150, labor_cost=50),
    ]
    date_spec = spec("total_cost", x="date")
    res = await engine.execute_explorer_explain("F", None, date_spec, "2026-10-07", None, FINANCE, "zh-CN", rows_override=rows)
    assert res["status"] == "ok"
    assert res["bucketValue"] == 800.0
    assert res["shareOfTotalPct"] == 80.0
    assert res["ratioToAverage"] == 1.6
    assert res["rowCount"] == 2
    assert "猪蹄" in res["headline"]
    assert [d["dimension"] for d in res["drivers"]] == ["product", "cost_component"]
    assert res["drivers"][0]["items"][0]["sharePct"] == 75.0
    assert res["drivers"][1]["items"][0]["key"] == "material_cost"

    # Non-price viewer cannot explain total_cost
    denied = await engine.execute_explorer_explain("F", None, date_spec, "2026-10-07", None, VIEW, "en-US", rows_override=rows)
    assert denied["status"] == "forbidden"

    # Italian localization on product bucket
    prod_spec = spec("actual_qty", x="product")
    res_it = await engine.execute_explorer_explain("F", None, prod_spec, "P1", None, VIEW, "it-IT", rows_override=rows)
    assert res_it["status"] == "ok"
    assert "record." in res_it["headline"]
    assert res_it["drivers"][0]["dimension"] == "date"


async def test_ai_show_pareto_validation_and_coercion(deps):
    c = await catalog(deps, REPORT, VIEW)
    deps.llm.return_value = json.dumps({
        "mode": "edit",
        "patch": {},
        "viewPatch": {"showPareto": True},
        "summary": "Enabled Pareto curve",
        "unsupportedReason": None,
    })
    res = await ai.ai_edit_chart_spec(
        spec("good_qty", dataset=REPORT, x="product", chartType="combo"),
        "show pareto",
        c,
        "en-US",
    )
    assert res["unsupportedReason"] is None
    assert res["viewPatch"] == {"showPareto": True}
    assert res["patch"]["chartType"] == "bar"
    assert res["patch"]["sort"] == {"by": "y", "order": "desc"}


def test_explain_and_views_routes_enforce_identity_and_roundtrip(client, deps, monkeypatch):
    # Foreign factory denied on /explain and /views
    assert client.post(BASE + "/explain", json=dict(factoryId="foreign", spec=spec("actual_qty"), xValue=DAY)).status_code == 403
    assert client.get(BASE + "/views", params={"factory_id": "foreign", "dataset": NATIVE}).status_code == 403
    assert client.post(
        BASE + "/views",
        json=dict(factoryId="foreign", dataset=NATIVE, name="V1", spec=spec("actual_qty")),
    ).status_code == 403
    assert client.delete(BASE + "/views/sv_1", params={"factory_id": "foreign", "dataset": NATIVE}).status_code == 403

    store = []

    async def fake_list(fid, ds):
        return list(store)

    async def fake_upsert(fid, ds, name, sp, opts, created_by=""):
        item = {"id": "sv_1", "name": name, "spec": sp, "viewOptions": opts, "shared": True, "createdAt": 123}
        store[:] = [item]
        return list(store)

    async def fake_delete(fid, ds, vid):
        store[:] = [x for x in store if x["id"] != vid]
        return list(store)

    monkeypatch.setattr(api, "list_saved_views", fake_list)
    monkeypatch.setattr(api, "upsert_saved_view", fake_upsert)
    monkeypatch.setattr(api, "delete_saved_view", fake_delete)

    saved = client.post(
        BASE + "/views",
        json=dict(
            dataset=NATIVE,
            name="Top Products",
            spec=spec("actual_qty", x="product"),
            viewOptions={"showPareto": True, "evil": "drop"},
        ),
    ).json()
    assert saved["success"] and saved["data"][0]["name"] == "Top Products"
    assert saved["data"][0]["viewOptions"] == {"showPareto": True}

    listed = client.get(BASE + "/views", params={"dataset": NATIVE}).json()
    assert listed["success"] and len(listed["data"]) == 1

    deleted = client.delete(BASE + "/views/sv_1", params={"dataset": NATIVE}).json()
    assert deleted["success"] and deleted["data"] == []

    # Invalid dataset mismatch rejected
    bad = client.post(
        BASE + "/views",
        json=dict(dataset=COST, name="Bad", spec=spec("actual_qty")),
    )
    assert bad.status_code == 422

    # /explain happy path
    expl = client.post(BASE + "/explain", json=dict(spec=spec("actual_qty"), xValue=DAY)).json()
    assert expl["success"] and expl["data"]["status"] == "ok"
