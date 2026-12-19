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
                product_id TEXT, product_name TEXT, product_category TEXT, amount INTEGER,
                quantity INTEGER DEFAULT 1, profit INTEGER, cost INTEGER,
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
        db.exec_driver_sql("CREATE TABLE smart_bi_pg_excel_uploads (id INTEGER, factory_id TEXT, upload_status TEXT)")
        db.exec_driver_sql("""INSERT INTO smart_bi_pg_excel_uploads VALUES
            (12,'F001','COMPLETED'), (13,'F001','COMPLETED'),
            (14,'F002','COMPLETED'), (15,'F001','FAILED')""")
        db.exec_driver_sql("CREATE TABLE smart_bi_dynamic_data (factory_id TEXT, upload_id INTEGER, row_data TEXT)")
        for tenant, batch, day, amount in [
            ("F001", 12, "08-31", 13), ("F001", 13, "08-31", 17),
            ("F001", 12, "09-01", 29), ("F001", 13, "09-01", 41),
            ("F001", 12, "09-02", 0), ("F001", 13, "09-03", None),
            ("F002", 12, "08-31", 999), ("F001", 14, "08-31", 999),
            ("F001", 15, "08-31", 999),
        ]:
            row = {"订单日期": "2026-" + day, "销售金额": amount, "数量": 1,
                   "产品分类": str(batch), "产品名称": "sample", "客户名称": "C"}
            db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES (?,?,?)",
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
            SELECT factory_id, upload_id, json_set(row_data, '$.产品名称', 'other')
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
        db.exec_driver_sql("INSERT INTO smart_bi_dynamic_data VALUES ('F001',12,?)",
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
