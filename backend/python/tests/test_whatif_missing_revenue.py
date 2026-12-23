"""B676: What-If simulate must not invent revenue when the upload has none.

Before 2026-12-11 ``WhatIfSimulator._extract_cost_structure`` fell back to a synthetic
revenue of 1,000,000 with a 65% cost rate whenever no revenue column was found, and
the route answered success with those made-up figures. Now the route says the revenue
column is missing and returns no figures. Exercised through the real route
(``POST /api/smartbi/whatif/simulate`` behind the JWT middleware) with ``rawData``.
"""
from __future__ import annotations

import time

import jwt
import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from auth_middleware import JWTAuthMiddleware
from smartbi.api import whatif
from smartbi.services.whatif_simulator import MissingRevenueError, WhatIfSimulator, ScenarioInput

PATH = "/api/smartbi/whatif/simulate"
SECRET = "local-whatif-missing-revenue-signing-secret"
FACTORY = "WHATIF-B676"


def _headers(role="finance_manager"):
    claims = {"role": role, "userId": 7, "factoryId": FACTORY, "exp": int(time.time()) + 120}
    return {"Authorization": f"Bearer {jwt.encode(claims, SECRET, algorithm='HS256')}"}


@pytest.fixture
async def client(monkeypatch):
    async def prices(request):
        return request.state.role == "finance_manager"

    monkeypatch.setattr(whatif, "can_view_insight_prices", prices, raising=False)
    app = FastAPI()
    app.add_middleware(JWTAuthMiddleware, jwt_secret=SECRET)
    app.include_router(whatif.router, prefix="/api/smartbi/whatif")
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
        yield c


def _body(rows):
    return {"rawData": rows, "scenarios": [{"name": "s1", "priceChangePct": 10}]}


NO_REVENUE_ROWS = [{"产品": "甲", "产量": 120, "工时": 8}, {"产品": "乙", "产量": 80, "工时": 6}]


def _assert_no_made_up_figures(response):
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is False
    assert body["costStructure"] is None and body["scenarios"] is None
    assert body["sensitivityMatrix"] is None and body["comparisonChart"] is None
    for fake in ("1000000", "1000000.0", "650000", "350000"):
        assert fake not in response.text, fake
    return body


async def test_missing_revenue_column_is_a_clear_error_not_one_million(client):
    response = await client.post(PATH, json=_body(NO_REVENUE_ROWS), headers=_headers())
    body = _assert_no_made_up_figures(response)
    assert "未找到收入列" in body["error"]


async def test_missing_revenue_column_same_answer_without_price_permission(client):
    response = await client.post(PATH, json=_body(NO_REVENUE_ROWS), headers=_headers("warehouse_worker"))
    body = _assert_no_made_up_figures(response)
    assert "未找到收入列" in body["error"]


async def test_revenue_column_summing_to_zero_is_an_error(client):
    rows = [{"产品": "甲", "销售额": 0, "成本": 0}]
    response = await client.post(PATH, json=_body(rows), headers=_headers())
    body = _assert_no_made_up_figures(response)
    assert "收入列「销售额」合计不大于 0" in body["error"]


async def test_positive_control_real_revenue_still_simulates(client):
    rows = [{"产品": "甲", "销售额": 4321.5, "成本": 1200.25}]
    response = await client.post(PATH, json=_body(rows), headers=_headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is True and body["amountsHidden"] is False
    assert body["costStructure"]["totalRevenue"] == 4321.5
    assert body["scenarios"][0]["currentRevenue"] == 4321.5


def test_simulator_raises_instead_of_synthesizing():
    import pandas as pd

    with pytest.raises(MissingRevenueError):
        WhatIfSimulator().simulate(pd.DataFrame(NO_REVENUE_ROWS), [ScenarioInput()])


# ---------------------------------------------------------------------------
# B676-R2 (review P1-b / P2-c): cost and revenue come only from named columns.
# ---------------------------------------------------------------------------

async def test_no_cost_column_is_a_clear_error_not_default_ratios(client):
    """Before R2: revenue 5000 with no cost column gave cost 3750 (0.35+0.25+0.10+0.05)."""
    response = await client.post(PATH, json=_body([{"产品": "甲", "销售额": 5000}]), headers=_headers())
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["success"] is False and body["costStructure"] is None and body["scenarios"] is None
    assert "未找到成本列" in body["error"]
    for fake in ("3750", "0.35", "0.25", "0.75"):
        assert fake not in response.text, fake


async def test_component_columns_give_only_their_own_ratios(client):
    rows = [{"产品": "甲", "销售额": 1000, "原料成本": 300, "人工成本": 200}]
    response = await client.post(PATH, json=_body(rows), headers=_headers())
    body = response.json()
    assert body["success"] is True, body
    structure = body["costStructure"]
    assert structure["totalCost"] == 500 and structure["grossMargin"] == 0.5
    assert structure["ingredientRatio"] == 0.3 and structure["laborRatio"] == 0.2
    assert structure["rentRatio"] is None and "otherRatio" not in structure  # no default 0.10 / 0.05
    assert structure["revenueColumn"] == "销售额" and structure["costColumns"] == ["原料成本", "人工成本"]


async def test_total_cost_column_wins_over_a_component(client):
    rows = [{"产品": "甲", "销售额": 1000, "原料成本": 300, "总成本": 700}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["costStructure"]["totalCost"] == 700 and body["costStructure"]["costColumns"] == ["总成本"]


@pytest.mark.parametrize("header", ["采购金额", "成本合计", "费用金额"])
async def test_cost_like_amount_column_is_never_revenue(client, header):
    rows = [{"产品": "甲", header: 800, "成本": 100}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["success"] is False and "未找到收入列" in body["error"]


@pytest.mark.parametrize("header", [
    "库存数量合计", "销售数量合计", "Sales Units", "退款金额", "退款金额（元）", "库存数量",
    "salesQty", "Sales Refund Amount", "退款收入", "合计", "库存金额",
    "Sales (pcs)", "Sales (kg)", "Sales Pieces", "Sales_KG", "Sales (公斤)",
    "Sales (件)", "Sales (吨)", "Sales（箱）", "Sales_斤", "Sales (千吨)", "Sales (万盒)",
    "Sales (万件)", "Sales (tons)", "Sales (千件)", "Sales (ton)",
    "Sales (万箱)", "Sales (千箱)", "Sales (box)", "Sales (boxes)",
    "Sales (liter)", "Sales (liters)", "Sales (L)", "Sales (litre)", "Sales (litres)",
    "Sales (lb)", "Sales (ml)",
    "Sales (万只)", "Sales (订单量)",
])
async def test_non_revenue_metrics_do_not_produce_a_simulation(client, header):
    rows = [{header: 120, "总成本": 80}]
    response = await client.post(PATH, json=_body(rows), headers=_headers())
    assert "未找到收入列" in _assert_no_made_up_figures(response)["error"]


@pytest.mark.parametrize("header", ["营业收入", "销售金额合计", "Net Sales", "Sales", "Asset Sales", "Amount", "Sales (USD)", "配件销售额", "打印机销售额",
                                    "Net Sales（万元）", "Sales Amount (USD)", "Sales_CNY", "Sales Value"])
async def test_real_amount_is_used_after_non_revenue_metrics(client, header):
    rows = [{"Sales Units": 120, "Sales (pcs)": 30, "Sales (kg)": 15,
             "Sales (件)": 45, "Sales (吨)": 10,
             "Sales (万件)": 12, "Sales (tons)": 25,
             "Sales (千件)": 120, "Sales (ton)": 120,
             "Sales (万箱)": 120, "Sales (千箱)": 120,
             "Sales (box)": 120, "Sales (boxes)": 120,
             "Sales (lb)": 120, "Sales (ml)": 120,
             "退款金额": 20, header: 900, "总成本": 80}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["success"] is True, body
    assert body["costStructure"]["revenueColumn"] == header
    assert body["scenarios"][0]["currentRevenue"] == 900


@pytest.mark.parametrize("header", [
    "Sales (万件)", "Sales (tons)", "Sales (千件)", "Sales (ton)",
    "Sales (万台)", "Sales (千台)", "Sales (万箱)", "Sales (千箱)", "Sales (box)", "Sales (boxes)",
    "Sales (万瓶)", "Sales (万斤)", "Sales (万包)", "Sales (万吨)", "Sales (万袋)",
    "Sales (千瓶)", "Sales (cartons)", "Sales (carton)", "Sales (台数)", "Sales (箱数)",
    "Sales (千吨)", "Sales (万盒)", "Sales (千袋)", "Sales (万个)", "Sales (千升)",
    "Sales (liter)", "Sales (liters)", "Sales (L)", "Sales (litre)", "Sales (litres)",
    "Sales (毫升)", "Sales (dozens)", "Sales (dozen)", "Sales (打)",
    "Sales (orders)", "Sales (万双)", "Sales (双)", "Sales (bottles)", "Sales (bottle)", "Sales (bags)",
    "Sales (bag)", "Sales (pack)",
    "Sales (千双)", "Sales (订单数)", "Sales (瓶数)",
    "Sales (cases)", "Sales (case)",
    "Sales (lb)", "Sales (ml)", "Sales (g)", "Sales (lbs)", "Sales (packs)", "Sales (pairs)", "Sales (oz)",
])
def test_quantity_only_sales_raise_missing_revenue(header):
    import pandas as pd

    with pytest.raises(MissingRevenueError):
        WhatIfSimulator().simulate(pd.DataFrame([{header: 120, "总成本": 80}]), [ScenarioInput()])


@pytest.mark.parametrize("header", [
    "Sales (万件)", "Sales (tons)", "Sales (千件)", "Sales (ton)",
    "Sales (万台)", "Sales (千台)", "Sales (万箱)", "Sales (千箱)", "Sales (box)", "Sales (boxes)",
    "Sales (万瓶)", "Sales (万斤)", "Sales (万包)", "Sales (万吨)", "Sales (万袋)",
    "Sales (千瓶)", "Sales (cartons)", "Sales (carton)", "Sales (台数)", "Sales (箱数)",
    "Sales (千吨)", "Sales (万盒)", "Sales (千袋)", "Sales (万个)", "Sales (千升)",
    "Sales (liter)", "Sales (liters)", "Sales (L)", "Sales (litre)", "Sales (litres)",
    "Sales (毫升)", "Sales (dozens)", "Sales (dozen)", "Sales (打)",
    "Sales (orders)", "Sales (万双)", "Sales (双)", "Sales (bottles)", "Sales (bottle)", "Sales (bags)",
    "Sales (bag)", "Sales (pack)",
    "Sales (千双)", "Sales (订单数)", "Sales (瓶数)",
    "Sales (lb)", "Sales (ml)", "Sales (g)", "Sales (lbs)", "Sales (packs)", "Sales (pairs)", "Sales (oz)",
])
def test_quantity_sales_do_not_override_amount(header):
    import pandas as pd

    rows = [{header: 120, "Amount": 900, "总成本": 80}]
    result = WhatIfSimulator().simulate(pd.DataFrame(rows), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "Amount"
    assert result["costStructure"]["totalRevenue"] == 900


@pytest.mark.parametrize("unit", [
    "桶", "单", "千桶", "万单", "罐", "支", "张", "份", "批", "笔", "辆", "条", "根",
    "未知单位", "barrels", "widgets",
    "只", "千只", "万只", "订单量",
    "set", "sets", "pair", "pairs", "pallet", "pallets", "pack", "packs",
    "bag", "bags", "bottle", "bottles", "carton", "cartons", "dozen", "dozens",
    "box", "boxes", "case", "cases", "piece", "pieces",
])
@pytest.mark.parametrize("amount_position", ["absent", "first", "last"])
def test_sales_quantity_units_never_supply_revenue(unit, amount_position):
    import pandas as pd

    row = {f"Sales ({unit})": 120, "总成本": 80}
    simulator = WhatIfSimulator()
    if amount_position == "absent":
        with pytest.raises(MissingRevenueError):
            simulator.simulate(pd.DataFrame([row]), [ScenarioInput()])
        return

    row = {"Amount": 900, **row} if amount_position == "first" else {**row, "Amount": 900}
    result = simulator.simulate(pd.DataFrame([row]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "Amount"
    assert result["costStructure"]["totalRevenue"] == 900


@pytest.mark.parametrize("header", ["Sales (桶)", "Sales（单）", "Net Sales [widgets]", "Sales_桶", "Sales barrels"])
@pytest.mark.parametrize("amount_first", [True, False])
def test_qualified_sales_cannot_displace_usd_amount(header, amount_first):
    import pandas as pd

    columns = [(header, 120), ("Amount (USD)", 900)]
    row = dict(reversed(columns) if amount_first else columns)
    row["总成本"] = 80
    result = WhatIfSimulator().simulate(pd.DataFrame([row]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "Amount (USD)"
    assert result["costStructure"]["totalRevenue"] == 900


@pytest.mark.parametrize("header", [
    "Number of Sales", "numberOfSales", "NUMBER_OF_SALES", "Number of Net Sales",
    "# Net Sales", "#GrossSales", "#_Asset_Sales", "Total # Sales",
    "No. of Sales", "# of Sales", "# Sales", "NO_OF_SALES", "No.of Net Sales", "#ofSales", "Sales (kg)",
])
def test_sales_count_prefix_is_not_revenue(header):
    import pandas as pd

    simulator = WhatIfSimulator()
    row = {header: 120, "Cost": 75}
    with pytest.raises(MissingRevenueError, match="未找到收入列"):
        simulator.simulate(pd.DataFrame([row]), [ScenarioInput()])

    for data in ({**row, "Amount": 900}, {"Amount": 900, **row}, {"Amount": 900, "Cost": 75}):
        result = simulator.simulate(pd.DataFrame([data]), [ScenarioInput()])
        assert result["costStructure"]["revenueColumn"] == "Amount"
        assert result["costStructure"]["totalRevenue"] == 900


@pytest.mark.parametrize("header", ["Daily # Sales", "Weekly # Net Sales"])
@pytest.mark.parametrize("with_amount", [False, True])
def test_period_sales_count_is_not_revenue(header, with_amount):
    import pandas as pd

    row = {header: 10, "原料成本": 5}
    simulator = WhatIfSimulator()
    if not with_amount:
        with pytest.raises(MissingRevenueError, match="未找到收入列"):
            simulator.simulate(pd.DataFrame([row]), [ScenarioInput()])
        return

    row["Amount"] = 1000
    result = simulator.simulate(pd.DataFrame([row]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "Amount"
    assert result["costStructure"]["totalRevenue"] == 1000


@pytest.mark.parametrize("header", ["Refund Sales", "Refunded Sales", "Returned Sales"])
def test_refund_or_return_sales_are_not_revenue(header):
    import pandas as pd

    row = {header: 120, "Total Cost": 80}
    with pytest.raises(MissingRevenueError, match="未找到收入列"):
        WhatIfSimulator().simulate(pd.DataFrame([row]), [ScenarioInput()])


@pytest.mark.parametrize("header", ["Refunded Sales", "Returned Sales"])
def test_refunded_or_returned_sales_do_not_override_net_sales(header):
    import pandas as pd

    row = {header: 120, "Net Sales": 900, "Total Cost": 80}
    result = WhatIfSimulator().simulate(pd.DataFrame([row]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "Net Sales"
    assert result["costStructure"]["totalRevenue"] == 900


@pytest.mark.parametrize("header, is_revenue", [
    ("销售金额占比", False),
    ("销售金额增长率", False),
    ("销售金额同比增幅", False),
    ("销售金额环比增速", False),
    ("净收入同比", False),
    ("营业收入环比", False),
    ("营收增幅", False),
    ("销售额增速", False),
    ("Revenue Growth", False),
    ("RevenueGrowth", False),
    ("Revenue YoY", False),
    ("Revenue MoM", False),
    ("销售金额（%）", False),
    ("销售金额（％）", False),
    ("Revenue Growth (%)", False),
    ("Revenue Growth (％)", False),
    ("销售金额", True),
    ("销售金额（元）", True),
    ("营业收入（万元）", True),
    ("Revenue (USD)", True),
    ("Revenue (CAD)", True),
    ("Revenue Share", False),
    ("RevenueShare", False),
    ("Revenue Ratio", False),
    ("Revenue Percentage", False),
    ("Revenue Rate", False),
    ("Revenue Mix", False),
    ("Revenue Index", False),
    ("Revenue Amount (INR)", True),
    ("Sales (INR)", True),
])
@pytest.mark.parametrize("amount_position", ["absent", "first", "last"])
def test_sales_amount_ratios_are_not_revenue(header, is_revenue, amount_position):
    import pandas as pd

    row = {header: 0.12, "Cost": 75}
    if amount_position == "first":
        row = {"Amount": 900, **row}
    elif amount_position == "last":
        row["Amount"] = 900
    df = pd.DataFrame([row])
    if not is_revenue and amount_position == "absent":
        with pytest.raises(MissingRevenueError, match="未找到收入列"):
            WhatIfSimulator().simulate(df, [ScenarioInput()])
        return

    structure = WhatIfSimulator().simulate(df, [ScenarioInput()])["costStructure"]
    expected = header if is_revenue else "Amount"
    assert structure["revenueColumn"] == expected
    assert structure["totalRevenue"] == row[expected]


@pytest.mark.parametrize("header", [
    "Sales (CAD)", "Sales (USD)", "Net Sales [CAD]", "Sales (AUD)", "Sales (NZD)",
])
@pytest.mark.parametrize("amount_position", ["absent", "first", "last"])
def test_sales_currency_is_revenue(header, amount_position):
    import pandas as pd

    row = {header: 120, "Cost": 75}
    if amount_position == "first":
        row = {"Amount": 900, **row}
    elif amount_position == "last":
        row["Amount"] = 900
    result = WhatIfSimulator().simulate(pd.DataFrame([row]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == header
    assert result["costStructure"]["totalRevenue"] == 120


@pytest.mark.parametrize("header", ["Sales (cases)", "Sales (case)", "Refund Amount (USD)"])
async def test_cases_and_refunds_are_not_revenue(client, header):
    response = await client.post(PATH, json=_body([{header: 120, "总成本": 75}]), headers=_headers())
    assert "未找到收入列" in _assert_no_made_up_figures(response)["error"]


@pytest.mark.parametrize("header", ["Amount", "Amount (USD)", "Amount (CAD)", "Amount (INR)"])
async def test_cases_do_not_override_amount(client, header):
    rows = [{"Sales (cases)": 120, header: 900, "总成本": 75}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["success"] is True, body
    assert body["costStructure"]["revenueColumn"] == header
    assert body["costStructure"]["totalRevenue"] == 900
    assert body["scenarios"][0]["currentRevenue"] == 900


@pytest.mark.parametrize("header", ["金额", "金额（元）", "金额(元)", "Amount (USD)"])
async def test_generic_amount_column_is_used_and_named(client, header):
    rows = [{"产品": "甲", header: 900, "成本": 300}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["success"] is True
    assert body["costStructure"]["revenueColumn"] == header and body["costStructure"]["totalRevenue"] == 900


def test_short_header_is_not_matched_backwards():
    """Before R2 a header "a" matched keyword "sales" ("a" in "sales")."""
    import pandas as pd

    with pytest.raises(MissingRevenueError):
        WhatIfSimulator().simulate(pd.DataFrame([{"a": 500, "成本": 100}]), [ScenarioInput()])


async def test_column_names_are_masked_without_price_permission(client):
    rows = [{"产品": "甲", "销售额": 1000, "原料成本": 300}]
    response = await client.post(PATH, json=_body(rows), headers=_headers("warehouse_worker"))
    body = response.json()
    assert body["amountsHidden"] is True and all(v is None for v in body["costStructure"].values())
    assert "1000" not in response.text and "300" not in response.text


# ---------------------------------------------------------------------------
# B676-R3 (review P2-f / P2-h)
# ---------------------------------------------------------------------------

ROWS = [{"产品": "甲", "销售额": 1000, "成本": 400}]


async def test_default_elasticity_is_returned_as_an_assumption(client):
    body = (await client.post(PATH, json=_body(ROWS), headers=_headers())).json()
    assert body["success"] is True
    assumption, = body["assumptions"]
    assert assumption["field"] == "elasticity" and assumption["value"] == -1.2
    assert assumption["assumed"] is True and assumption["source"] == "default"
    assert "系统默认假设" in assumption["text"] and "不是从上传数据算出的" in assumption["text"]


async def test_requested_elasticity_is_labelled_as_from_the_request(client):
    body = (await client.post(PATH, json={**_body(ROWS), "elasticity": -0.8}, headers=_headers())).json()
    assumption, = body["assumptions"]
    assert assumption["value"] == -0.8 and assumption["source"] == "request" and assumption["assumed"] is True


async def test_assumption_is_shown_without_price_permission_and_carries_no_amount(client):
    response = await client.post(PATH, json=_body(ROWS), headers=_headers("warehouse_worker"))
    body = response.json()
    assert body["amountsHidden"] is True and body["assumptions"][0]["source"] == "default"
    assert "1000" not in response.text and "400" not in response.text


async def test_english_words_match_whole_words_only(client):
    """'rent' must not hit 'Current' / 'parent'; 'Current Sales' is revenue, not excluded."""
    rows = [{"Current Sales": 1000, "Total Cost": 400, "current_flag": 7, "parent_id": 3}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    assert body["success"] is True, body
    structure = body["costStructure"]
    assert structure["revenueColumn"] == "Current Sales" and structure["totalRevenue"] == 1000
    assert structure["costColumns"] == ["Total Cost"] and structure["rentRatio"] is None


async def test_english_rent_column_still_counts(client):
    rows = [{"Revenue": 1000, "Rent": 100, "Labor Cost": 200}]
    body = (await client.post(PATH, json=_body(rows), headers=_headers())).json()
    structure = body["costStructure"]
    assert structure["rentRatio"] == 0.1 and structure["laborRatio"] == 0.2 and structure["totalCost"] == 300


def test_camel_case_header_is_split():
    import pandas as pd

    result = WhatIfSimulator().simulate(pd.DataFrame([{"currentSales": 500, "totalCost": 100}]), [ScenarioInput()])
    assert result["costStructure"]["revenueColumn"] == "currentSales"
