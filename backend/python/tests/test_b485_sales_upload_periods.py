"""B485: exercise both sales SQL paths over already imported upload batches."""

import json
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import pytest
from fastapi import FastAPI, Request
from httpx import AsyncClient
from sqlalchemy import create_engine

from smartbi import config
from smartbi.database import connection
from smartbi_compat.api import analysis_sales as sales
from smartbi_compat.auth import AuthContext
from smartbi_compat.tenant import TenantType
from tests.java_price_policy_stub import install_price_policy

pytestmark = pytest.mark.api_endpoint("analysis_sales")


@pytest.fixture
def app(monkeypatch, tmp_path):
    # Separate connections in worker threads must see the same committed rows.
    engine = create_engine("sqlite:///" + (tmp_path / "sales.db").as_posix())
    with engine.begin() as db:
        db.exec_driver_sql("""
            CREATE TABLE smart_bi_sales_data (
                factory_id TEXT, upload_id INTEGER, order_date DATE,
                product_id TEXT, product_name TEXT, product_category TEXT, amount NUMERIC(15,2),
                quantity NUMERIC(15,4) DEFAULT 1, profit INTEGER, cost INTEGER,
                monthly_target INTEGER, salesperson_name TEXT, customer_name TEXT
            )
        """)
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_id, product_category, amount)
            VALUES
                ('F001', 101, '2026-10-31', 'a1', 'A', 11),
                ('F001', 202, '2026-10-31', 'b1', 'B', 23),
                ('F001', 101, '2026-11-01', 'a2', 'A', 37),
                ('F001', 202, '2026-11-01', 'b2', 'B', 53),
                ('F001', 202, '2026-11-02', 'b3', 'B', 97),
                ('F002', 303, '2026-10-31', 'x', 'X', 999)
        """)

    @asynccontextmanager
    async def acquire():
        yield object()

    monkeypatch.setattr(config, "get_cretas_pool", AsyncMock(
        return_value=SimpleNamespace(acquire=acquire)))
    monkeypatch.setattr(sales, "get_tenant_type", AsyncMock(return_value=TenantType.FACTORY))
    monkeypatch.setenv("SMARTBI_GOLD_READ_PRIMARY_ENABLED", "false")
    monkeypatch.setattr(sales, "_get_sync_engine", lambda: engine)
    monkeypatch.setattr(connection, "is_postgres_enabled", lambda: True)
    monkeypatch.setattr(connection, "get_cretas_db_context", engine.connect)
    dynamic = create_engine("sqlite:///" + (tmp_path / "dynamic.db").as_posix())
    with dynamic.begin() as db:
        db.exec_driver_sql("""CREATE TABLE smart_bi_pg_excel_uploads (
            id INTEGER, factory_id TEXT, upload_status TEXT, sheet_name TEXT, context_info TEXT)""")
        db.exec_driver_sql("""INSERT INTO smart_bi_pg_excel_uploads (id, factory_id, upload_status) VALUES
            (12,'F001','COMPLETED'), (13,'F001','COMPLETED'),
            (14,'F002','COMPLETED'), (15,'F001','FAILED')""")
        db.exec_driver_sql("""CREATE TABLE smart_bi_pg_field_definitions (
            id INTEGER PRIMARY KEY, upload_id INTEGER, original_name TEXT, display_order INTEGER)""")
        db.exec_driver_sql("""CREATE TABLE smart_bi_dynamic_data (
            factory_id TEXT, upload_id INTEGER, row_data TEXT, sheet_name TEXT)""")
        for tenant, batch, day, amount in [
            ("F001", 12, "08-31", 13), ("F001", 13, "08-31", 17),
            ("F001", 12, "09-01", 29), ("F001", 13, "09-01", 41),
            ("F001", 12, "09-02", 0), ("F001", 13, "09-03", None),
            ("F002", 12, "08-31", 999), ("F001", 14, "08-31", 999),
            ("F001", 15, "08-31", 999),
        ]:
            row = {"订单日期": "2026-" + day, "销售金额": amount, "数量": 1,
                   "产品分类": str(batch), "产品名称": "sample", "客户名称": "C"}
            db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES (?,?,?,NULL)",
                               (tenant, batch, json.dumps(row, ensure_ascii=False)))
    monkeypatch.setattr(connection, "get_db_context", dynamic.connect)

    async def analytics_reader(request: Request):
        auth = AuthContext(1, "tester", "F001", "factory_super_admin")
        request.state.auth_method = "jwt"
        request.state.user_id = auth.user_id
        request.state.factory_id = auth.factory_id
        request.state.role = auth.role
        return auth

    api = FastAPI()
    api.include_router(sales.router)
    api.dependency_overrides[sales.require_analytics_read] = analytics_reader
    try:
        yield api
    finally:
        engine.dispose()
        dynamic.dispose()


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end,expected", [
    ("08-31", "08-31", [30]), ("09-01", "09-01", [70]),
    ("08-31", "09-01", [30, 70]), ("09-02", "09-02", [0]),
    ("09-03", "09-03", []),
])
async def test_dynamic_sales_period(app, monkeypatch, start, end, expected):
    sales_policy(monkeypatch, True)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales",
                                    params={"startDate": "2026-" + start, "endDate": "2026-" + end})
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"] if c["key"] == "SALES_AMOUNT"] == (
        [sum(expected)] if expected else [])
    assert [p["amount"] for p in data["trendChart"]["data"]] == expected
    assert sum(p["value"] for p in data["productRanking"]) == sum(expected)


@pytest.mark.asyncio
async def test_partial_import_and_category(app, monkeypatch):
    sales_policy(monkeypatch, True)
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_category, customer_name, amount)
            VALUES ('F001',12,'2026-08-31','12','C',13),
                   ('F001',12,'2026-08-31','12','C',5)
        """)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for category, total in [("all", 35), ("12", 18), ("13", 17)]:
            response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
                "startDate": "2026-08-31", "endDate": "2026-08-31", "category": category,
            })
            data = response.json()["data"]
            assert data["overview"]["kpiCards"][0]["rawValue"] == total
            assert data["trendChart"]["data"][0]["amount"] == total
            assert sum(p["value"] for p in data["productRanking"]) == total


@pytest.mark.asyncio
@pytest.mark.parametrize("product,seller,quantity", [
    ("other", None, 1),
    ("sample", "Alice", 1),
    ("sample", None, 2),
])
async def test_partial_import_preserves_distinct_detail(app, monkeypatch, product, seller, quantity):
    sales_policy(monkeypatch, True)
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_category, customer_name, amount,
                 product_name, salesperson_name, quantity)
            VALUES ('F001',12,'2026-08-31','12','C',13,?,?,?)
        """, (product, seller, quantity))
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-31", "endDate": "2026-08-31", "category": "12",
        })
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [26, 2]
    assert data["trendChart"]["data"][0]["amount"] == 26
    assert sum(p["value"] for p in data["productRanking"]) == 26


@pytest.mark.asyncio
async def test_missing_import_product_cannot_choose_between_two_products(app, monkeypatch):
    sales_policy(monkeypatch, True)
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("""INSERT INTO smart_bi_dynamic_data
            SELECT factory_id, upload_id, json_set(row_data, '$.产品名称', 'other'), sheet_name
            FROM smart_bi_dynamic_data WHERE factory_id='F001' AND upload_id=12
            AND row_data ->> '订单日期' = '2026-08-31'""")
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_category, customer_name, amount)
            VALUES ('F001',12,'2026-08-31','12','C',13)
        """)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-31", "endDate": "2026-08-31", "category": "12",
        })
    assert response.status_code == 200
    assert [c["rawValue"] for c in response.json()["data"]["overview"]["kpiCards"]] == [39, 3]


@pytest.mark.asyncio
@pytest.mark.parametrize("product_key", ["产品名称", "产品名", "产品"])
@pytest.mark.parametrize("customer_key, quantity_key", [
    ("客户", "销售数量"), ("客户名称", "销售数量"), ("客户", "数量"),
])
async def test_sync_matches_sales_header_aliases(app, monkeypatch, product_key, customer_key, quantity_key):
    sales_policy(monkeypatch, True)
    row = {"订单日期": "2026-08-30", "销售金额": 13, product_key: "sample",
           "产品分类": "12", customer_key: "C", quantity_key: 2}
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,NULL)",
                           (json.dumps(row, ensure_ascii=False),))
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, order_date, product_name, product_category, customer_name, quantity, amount)
            VALUES ('F001','2026-08-30','sample','sample','C',2,13)
        """)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-30", "endDate": "2026-08-30", "category": "all",
        })
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [13, 1]
    assert [point["amount"] for point in data["trendChart"]["data"]] == [13]
    assert [product["value"] for product in data["productRanking"]] == [13]


@pytest.mark.asyncio
async def test_sync_without_upload_id_matches_one_detail_only(app, monkeypatch):
    sales_policy(monkeypatch, True)
    with connection.get_cretas_db_context() as db, db.begin():
        # data_sync stores the product name in both product columns.
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, order_date, product_name, product_category, customer_name, amount)
            VALUES ('F001','2026-08-31','sample','sample','C',13),
                   ('F001','2026-08-31','other','other','C',13)
        """)
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("""INSERT INTO smart_bi_dynamic_data
            SELECT * FROM smart_bi_dynamic_data WHERE upload_id=12 AND factory_id='F001'
            AND row_data ->> '订单日期' = '2026-08-31'""")
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for category, total, count in [("all", 56, 4), ("12", 26, 2)]:
            response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
                "startDate": "2026-08-31", "endDate": "2026-08-31", "category": category,
            })
            assert response.status_code == 200
            data = response.json()["data"]
            assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [total, count]
            assert data["trendChart"]["data"][0]["amount"] == total
            assert sum(p["value"] for p in data["productRanking"]) == total


@pytest.mark.asyncio
async def test_explicit_batch_match_cannot_also_consume_unlinked_sale(app, monkeypatch):
    sales_policy(monkeypatch, True)
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_name, product_category, customer_name, amount)
            VALUES ('F001',NULL,'2026-08-31','sample','sample','C',13),
                   ('F001',12,'2026-08-31','sample','12','C',13),
                   ('F001',99,'2026-08-31','sample','13','C',17)
        """)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-31", "endDate": "2026-08-31",
        })
        assert response.status_code == 200
        data = response.json()["data"]
        assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [60, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize("fields", [
    {"销售人员": "张三", "数量": 1},
    {"销售代表": " 张三 ", "销售数量": "无", "销售单价": 13, "销售成本": 5,
     "销售毛利率": 10, "销售利润": 8, "销售毛利额": 8, "销售区域": "南"},
    {"销售员": "李四", "业务员姓名": "张三", "销售客户全称": " C'1 ",
     "销售产品名": " P ", "数量": 7, "销售数量": None},
    {"销售代表": "  ", "销售数量": " ", "销售日期": "2026-08-30", "实收金额": 13},
    {"业务员姓名": None},
    {"客户全称": "A", "销售代表": "王", "业务员姓名": None, "销售数量": 0},
])
async def test_sync_workbook_copy(app, monkeypatch, fields):
    from openpyxl import Workbook
    from smartbi.api.data_sync import _extract_sales

    row = {"订单日期": "2026-08-30", "客户名称": "C", "产品名": "P", "产品分类": "12",
           **fields, "销售金额": 13}
    wb = Workbook()
    wb.active.title = "销售明细"
    wb.active.append(list(row))
    wb.active.append(list(row.values()))
    copies, error = _extract_sales(wb, "F001")
    assert error is None and len(copies) == 1
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""INSERT INTO smart_bi_sales_data
            (factory_id, order_date, product_name, product_category, customer_name,
             salesperson_name, quantity, amount)
            VALUES (:factory_id,:order_date,:product_name,:product_category,:customer_name,
                    :salesperson_name,:quantity,:amount)""", copies[0])
    with connection.get_db_context() as db, db.begin():
        if "客户全称" in fields:
            db.exec_driver_sql("""INSERT INTO smart_bi_pg_field_definitions
                (upload_id, original_name, display_order) VALUES (12,?,?)""",
                [(h, i) for i, h in reversed(list(enumerate(row)))])
        elif len(fields) > 2:
            db.exec_driver_sql("UPDATE smart_bi_pg_excel_uploads SET context_info=? WHERE id=12",
                               (json.dumps({"headers": list(row)}),))
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,NULL)",
                           (json.dumps(dict(reversed(row.items())), ensure_ascii=False),))
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',13,?,'采购明细')",
                           (json.dumps({"业务日期": "2026-08-30", "采购金额": 99, "业务员": "A"}),))
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for allowed in (True, False):
            sales_policy(monkeypatch, allowed)
            response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
                "startDate": "2026-08-30", "endDate": "2026-08-30", "category": "all",
            })
            assert response.status_code == 200
            data = response.json()["data"]
            if allowed:
                assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [13, 1]
                assert [p["amount"] for p in data["trendChart"]["data"]] == [13]
                assert [(p["name"], p["value"]) for p in data["productRanking"]] == [("12", 13)]
            else:
                assert data["amountsHidden"] is True
                assert data["trendChart"] == {} and data["productRanking"] == []
                assert all(c["key"] != "SALES_AMOUNT" for c in data["overview"]["kpiCards"])


@pytest.mark.asyncio
async def test_unknown_column_order_cannot_consume_distinct_sale(app, monkeypatch):
    sales_policy(monkeypatch, True)
    row = {"订单日期": "2026-08-30", "销售金额": 13, "销售员": "甲", "销售代表": "乙",
           "产品分类": "12", "产品名": "P", "数量": 1}
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,NULL)",
                           (json.dumps(row, ensure_ascii=False),))
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""INSERT INTO smart_bi_sales_data
            (factory_id, order_date, product_name, product_category, salesperson_name, amount)
            VALUES ('F001','2026-08-30','P','P','甲',13)""")
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-30", "endDate": "2026-08-30",
        })
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [26, 2]
    assert [p["amount"] for p in data["trendChart"]["data"]] == [26]


@pytest.mark.asyncio
async def test_generic_amount_requires_sales_sheet(app, monkeypatch):
    sales_policy(monkeypatch, True)
    with connection.get_db_context() as db, db.begin():
        for sheet, amount in [("销售明细", "1,230"), ("采购明细", 99), ("销售明细", None)]:
            row = {"销售日期": " 2026-08-30 ", "金额": amount, "产品分类": "12"}
            db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,?)",
                               (json.dumps(row), sheet))
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales", params={
            "startDate": "2026-08-30", "endDate": "2026-08-30",
        })
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [1230, 1]
    assert [p["amount"] for p in data["trendChart"]["data"]] == [1230]


@pytest.mark.asyncio
async def test_sync_blank_amount_stays_missing_while_synced_zero_reconciles(app, monkeypatch):
    """The extractor and dual-database merge must preserve NULL versus zero."""
    from datetime import datetime
    from openpyxl import Workbook
    from smartbi.api.data_sync import _extract_sales

    sales_policy(monkeypatch, True)
    day = "2026-10-15"
    workbook = Workbook()
    workbook.active.title = "销售明细"
    workbook.active.append(["订单日期", "客户名称", "产品名", "产品分类", "数量", "销售金额"])
    workbook.active.append([datetime(2026, 10, 15), "C", "真零", "真零", 1, 0])
    workbook.active.append([datetime(2026, 10, 15), "C", "缺金额", "缺金额", 1, None])

    synced, error = _extract_sales(workbook, "F001")
    assert error is None
    assert [row["amount"] for row in synced] == [0.0, None]

    with connection.get_db_context() as db, db.begin():
        for amount, product in [(0, "真零"), (None, "缺金额")]:
            payload = {"订单日期": day, "客户名称": "C", "产品名": product,
                       "产品分类": product, "数量": 1, "销售金额": amount}
            db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,'销售明细')",
                               (json.dumps(payload, ensure_ascii=False),))
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_name, product_category,
                 customer_name, quantity, amount)
            VALUES ('F001',NULL,?,?,?,?,?,?)
        """, [(day, product, product, "C", 1, amount)
               for amount, product in [(0, "真零"), (None, "缺金额")]])

    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales",
                                    params={"startDate": day, "endDate": day})
    assert response.status_code == 200
    data = response.json()["data"]
    cards = {card["key"]: card["rawValue"] for card in data["overview"]["kpiCards"]}
    assert cards["SALES_AMOUNT"] == 0
    assert cards["ORDER_COUNT"] == 1
    assert data["trendChart"]["data"] == [{"date": day, "amount": 0}]


@pytest.mark.asyncio
@pytest.mark.parametrize("layout", ["customer", "sequence", "date-first"])
@pytest.mark.parametrize("marker", ["合计", " 总计 "])
@pytest.mark.parametrize("sync", [False, True])
async def test_dated_sales_total_is_not_a_transaction(app, monkeypatch, marker, sync, layout):
    from openpyxl import Workbook
    from smartbi.api.data_sync import _extract_sales

    day = "2026-08-29"
    headers = ["订单日期", "客户全称", "产品名", "销售数量", "销售代表", "销售金额"]
    records = [[day, customer, "P", 1, "王", amount]
               for customer, amount in [("联合计算公司", 13), ("B", 7), (marker, 20)]]
    sequence = layout != "customer"
    if sequence:
        headers.insert(0, "序号")
        records = [[1] + records[0], [2] + records[1], [marker, day, "", "", None, "", 20]]
        if layout == "date-first":
            headers[0], headers[1] = headers[1], headers[0]
            for record in records:
                record[0], record[1] = record[1], record[0]
    # Dynamic JSON may have no header metadata and a different key order.
    payloads = [dict(zip(headers, row)) for row in records]
    if sequence and not sync:
        payloads[0]["备注"] = "合计"
        payloads[1]["序号"] = "总计-002"
    if sequence and sync:
        for payload in payloads:
            payload["序号"] = payload.pop("序号")
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,'销售明细')",
                           [(json.dumps(payload),) for payload in payloads])
    if sync:
        wb = Workbook()
        wb.active.title = "销售明细"
        wb.active.append(headers)
        for row in records:
            wb.active.append(row)
        copies, error = _extract_sales(wb, "F001")
        assert error is None
        if layout == "sequence":
            assert len(copies) == 2
        else:
            assert len(copies) == 3
        with connection.get_cretas_db_context() as db, db.begin():
            db.exec_driver_sql("""INSERT INTO smart_bi_sales_data
                (factory_id, order_date, product_name, product_category, customer_name,
                 salesperson_name, quantity, amount)
                VALUES (:factory_id,:order_date,:product_name,:product_category,:customer_name,
                        :salesperson_name,:quantity,:amount)""", copies)
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        for allowed in (True, False):
            sales_policy(monkeypatch, allowed)
            response = await client.get("/api/mobile/F001/smart-bi/analysis/sales",
                                        params={"startDate": day, "endDate": day})
            assert response.status_code == 200
            data = response.json()["data"]
            cards = data["overview"]["kpiCards"]
            if allowed:
                assert [c["rawValue"] for c in cards] == [20, 2]
                assert [p["amount"] for p in data["trendChart"]["data"]] == [20]
            else:
                assert data["amountsHidden"] is True
                assert data["trendChart"] == {} and data["productRanking"] == []
                assert all(c["key"] != "SALES_AMOUNT" for c in cards)


@pytest.mark.asyncio
@pytest.mark.parametrize("first", ["序号", "订单日期"])
async def test_sequence_total_preserves_partial_sync_and_equal_sales(app, monkeypatch, first):
    sales_policy(monkeypatch, True)
    day = "2026-08-29"
    headers = [first, "订单日期" if first == "序号" else "序号", "产品名", "产品分类", "销售金额"]
    payloads = [{"订单日期": day, "序号": seq, "产品名": product, "产品分类": product, "销售金额": amount}
                for seq, product, amount in [(1, "P", 10), (2, "P", 10), ("合计", "T", 20)]]
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("UPDATE smart_bi_pg_excel_uploads SET context_info=? WHERE id=12",
                           (json.dumps({"headers": headers}),))
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,'销售明细')",
                           [(json.dumps(payload),) for payload in payloads])
    # One of two identical details synced. Independent T and U sales both
    # survive, even when T has the exact identity of the dated total.
    imports = [("P", 10), ("U", 20), ("T", 20)]
    if first == "订单日期":
        imports.append(("T", 20))
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""INSERT INTO smart_bi_sales_data
            (factory_id, order_date, product_name, product_category, amount, quantity)
            VALUES ('F001',?,?,?,?,0)""", [(day, p, p, amount) for p, amount in imports])
    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales",
                                    params={"startDate": day, "endDate": day})
    assert response.status_code == 200
    data = response.json()["data"]
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [60, 4]
    assert [p["amount"] for p in data["trendChart"]["data"]] == [60]
    assert {p["name"]: p["value"] for p in data["productRanking"]} == {"P": 20, "T": 20, "U": 20}


@pytest.mark.asyncio
async def test_precision_normalized_identity_deduplicates_one_to_one(app, monkeypatch):
    """Dynamic precision must match the production NUMERIC(15,2)/(15,4) row."""
    sales_policy(monkeypatch, True)
    day = "2026-12-01"
    headers = ["订单日期", "序号", "产品名", "产品分类", "销售金额", "数量", "客户名称", "销售员"]
    payload = {
        "订单日期": day, "序号": 1, "产品名": "P", "产品分类": "P",
        "销售金额": "10.005", "数量": "1.23455", "客户名称": "C", "销售员": "S",
    }
    with connection.get_db_context() as db, db.begin():
        db.exec_driver_sql("UPDATE smart_bi_pg_excel_uploads SET context_info=? WHERE id=12",
                           (json.dumps({"headers": headers}),))
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,'销售明细')",
                           (json.dumps(payload),))
        # PostgreSQL production storage is NUMERIC(15,2) / NUMERIC(15,4).
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?,'销售明细')",
                           (json.dumps({**payload, "序号": 2}),))
    with connection.get_cretas_db_context() as db, db.begin():
        db.exec_driver_sql("""
            INSERT INTO smart_bi_sales_data
                (factory_id, upload_id, order_date, product_name, product_category,
                 customer_name, salesperson_name, quantity, amount)
            VALUES ('F001',12,?,?,?,?,?,?,?)
        """, (day, "P", "P", "C", "S", "1.2346", "10.01"))

    async with AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
        response = await client.get("/api/mobile/F001/smart-bi/analysis/sales",
                                    params={"startDate": day, "endDate": day})
    assert response.status_code == 200
    data = response.json()["data"]
    # One production row consumes one dynamic copy; the second real detail remains.
    assert [c["rawValue"] for c in data["overview"]["kpiCards"]] == [20.015, 2]
    assert [p["amount"] for p in data["trendChart"]["data"]] == [20.02]
    assert {p["name"]: p["value"] for p in data["productRanking"]} == {"P": 20.02}


def sales_policy(monkeypatch, allowed):
    return install_price_policy(
        monkeypatch, {"SALES_OR_FINANCE": allowed},
        identity={"factoryId": "F001", "userId": "1", "role": "factory_super_admin"},
    )


@pytest.mark.asyncio
async def test_sales_filters_both_uploads_in_summary_products_and_trend(app, monkeypatch):
    policy = sales_policy(monkeypatch, True)
    oct31, nov1 = "2026-10-31", "2026-11-01"
    # Categories identify contributions independently of the total.
    async with AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        for start, end, total, products, daily in [
            (oct31, oct31, 34, [("B", 23), ("A", 11)], [(oct31, 34)]),
            (nov1, nov1, 90, [("B", 53), ("A", 37)], [(nov1, 90)]),
            (oct31, nov1, 124, [("B", 76), ("A", 48)], [(oct31, 34), (nov1, 90)]),
        ]:
            response = await client.get(
                "/api/mobile/F001/smart-bi/analysis/sales",
                params={"startDate": start, "endDate": end},
            )
            assert response.status_code == 200
            data = response.json()["data"]
            cards = data["overview"]["kpiCards"]
            assert [c["rawValue"] for c in cards if c["key"] == "SALES_AMOUNT"] == [total]
            assert [(p["name"], p["value"]) for p in data["productRanking"]] == products
            assert [(p["date"], p["amount"]) for p in data["trendChart"]["data"]] == daily
    assert policy.asked == ["SALES_OR_FINANCE"] * 3


@pytest.mark.asyncio
@pytest.mark.parametrize("start,end", [("2026-10-31", "2026-11-01"), ("2026-08-31", "2026-09-01")])
async def test_sales_hides_both_uploads_amounts_when_denied(app, monkeypatch, start, end):
    policy = sales_policy(monkeypatch, False)
    async with AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get(
            "/api/mobile/F001/smart-bi/analysis/sales",
            params={"startDate": start, "endDate": end},
        )
    assert policy.asked == ["SALES_OR_FINANCE"]
    assert response.status_code == 200
    data = response.json()["data"]
    assert data["amountsHidden"] is True
    assert all(card["key"] != "SALES_AMOUNT" for card in data["overview"]["kpiCards"])
    assert data["productRanking"] == []
    assert data["trendChart"] == {}
