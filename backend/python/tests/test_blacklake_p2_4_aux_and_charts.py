"""P2.4 tests: 8 auxiliary Blacklake datasets, 6 new metrics, strict RBAC, and grounded ECharts configs."""
from __future__ import annotations

from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from smartbi.gold import external_ops_etl as etl
from smartbi.services.factory_charts import blacklake_metric as bm


def test_etl_specs_cover_all_16_ops_datasets():
    expected = {
        "finished_receipt", "stock_balance", "stock_movement", "work_order",
        "purchase_order_ext", "sale_order_ext", "bom_item", "partner_ledger",
        "invoicing_detail", "process_task", "work_order_audit", "purchase_requirement",
        "outsource_task", "outsource_movement", "partner_price", "ar_document",
    }
    assert set(etl.OPS_DATASETS) == expected
    assert set(etl._SPECS.keys()) == expected
    for ds in ("work_order_audit", "purchase_requirement", "partner_price", "ar_document"):
        assert ds in etl._REPLACE_DATASETS


def test_aux_etl_row_mappers_preserve_decimal_and_keys():
    inv = etl._invoicing_detail_rows([{
        "lineId": "1:2", "bizDate": "2026-12-20", "orderNo": "SO-1", "bizType": "销售出库",
        "partnerType": "customer", "partnerName": "叮咚", "warehouseName": "成品仓",
        "productCode": "P1", "productName": "牛肋条", "unit": "盒",
        "associatedOrderCode": "SO-1", "qty": "10", "restInvoiceQty": "10",
        "restInvoiceAmount": "200.50", "unitPrice": "20.05", "taxRate": "0.13",
    }])
    assert inv[0][0] == "1:2"
    assert inv[0][11] == Decimal("10")
    assert inv[0][15] == Decimal("200.50")

    tasks = etl._process_task_rows([{
        "taskId": "T1", "updatedDate": "2026-12-21", "workOrderCode": "GD1",
        "processName": "气调", "processStatus": "in_progress", "productCode": "P1",
        "isCurrentStage": "true", "planQty": "100", "outputSalary": "88.20",
    }])
    assert tasks[0][4] == "in_progress"
    assert tasks[0][14] == Decimal("88.20")

    audits = etl._work_order_audit_rows([{
        "auditKey": "unreturned:GD9", "asOfDate": "2026-12-25",
        "auditType": "unreturned_project", "workOrderCode": "GD9", "status": "not_returned_unverified",
    }])
    assert audits[0][2] == "unreturned_project"

    prs = etl._purchase_requirement_rows([{
        "reqCode": "PR1:100", "createdDate": "2026-12-22", "productCode": "M1",
        "approveStatus": "1", "lackStatus": "shortage", "reqQty": "500", "lackQty": "120.5",
    }])
    assert prs[0][13] == Decimal("120.5")

    outs = etl._outsource_task_rows([{
        "taskId": "O1", "outsourceDate": "2026-12-20", "orderCode": "WW1",
        "taskCode": "WW1-1", "productCode": "P1", "processName": "整单委外",
        "planQty": "500", "receivedGoodQty": "400", "pendingReceiveQty": "100",
    }])
    assert outs[0][19] == Decimal("100")

    moves = etl._outsource_movement_rows([{
        "movementId": "deliver_return:1", "bizDate": "2026-12-20",
        "direction": "deliver_return", "postTypeName": "发料", "orderCode": "WW1",
        "productCode": "P1", "qty": "500",
    }])
    assert moves[0][12] == Decimal("500")

    prices = etl._partner_price_rows([{
        "priceKey": "customer:1", "updatedDate": "2026-12-20", "partnerType": "customer",
        "partnerName": "叮咚", "productCode": "P1", "price": "22.70",
    }])
    assert prices[0][7] == Decimal("22.70")

    docs = etl._ar_document_rows([{
        "docKey": "receivable:1", "docDate": "2026-10-21", "docType": "receivable",
        "docNo": "YS1", "customerName": "胖东来", "overdueStatus": "overdue",
        "overdueDays": "65", "amount": "136084", "pendingAmount": "136084",
    }])
    assert docs[0][8] == "overdue"
    assert docs[0][10] == Decimal("136084")


@pytest.mark.asyncio
async def test_partner_price_and_ar_document_fail_closed_for_non_finance(monkeypatch):
    async def fake_configured(_fid):
        return True

    async def fake_no_finance(_req, _fid):
        return False

    monkeypatch.setattr(bm.snapshots, "has_configured_blacklake", fake_configured)
    monkeypatch.setattr(bm, "_has_full_finance_access", fake_no_finance)

    for metric in ("partner_price", "ar_document"):
        ans = await bm.answer(
            SimpleNamespace(), "LIUSHANMEN",
            bm.MetricQuery(metric, date(2026, 12, 1), date(2026, 12, 25)),
        )
        assert ans.status == "denied"
        assert ans.chart_config is None
        assert "136084" not in ans.text
        assert "22.70" not in ans.text


@pytest.mark.asyncio
async def test_invoicing_and_outsource_mask_amounts_without_finance(monkeypatch):
    async def fake_configured(_fid):
        return True

    async def fake_no_finance(_req, _fid):
        return False

    async def fake_invoicing(_fid, _s, _e):
        return [
            {"biz_type": "销售出库", "partner_name": "客户A", "product_name": "牛腱", "product_code": "P1",
             "order_no": "SO1", "rest_invoice_qty": Decimal("10"), "rest_invoice_amount": Decimal("99999.99")},
            {"biz_type": "采购入库", "partner_name": "供应商B", "product_name": "牛肉", "product_code": "M1",
             "order_no": "PO1", "rest_invoice_qty": Decimal("5"), "rest_invoice_amount": Decimal("12345.67")},
        ]

    async def fake_outsource_tasks(_fid, _s, _e):
        return [
            {"task_code": "WW1-1", "vendor_name": "华夏", "product_name": "牛腱", "product_code": "P1",
             "process_name": "套袋", "order_code": "WW1", "unit": "包", "task_status": "10",
             "plan_qty": Decimal("500"), "received_good_qty": Decimal("300"), "pending_receive_qty": Decimal("200"),
             "total_amount": Decimal("88888.00")},
            {"task_code": "WW1-2", "vendor_name": "华夏", "product_name": "牛腩", "product_code": "P2",
             "process_name": "套袋", "order_code": "WW1", "unit": "包", "task_status": "10",
             "plan_qty": Decimal("400"), "received_good_qty": Decimal("400"), "pending_receive_qty": Decimal("0"),
             "total_amount": Decimal("66666.00")},
        ]

    async def fake_outsource_moves(_fid, _s, _e):
        return [{"direction": "deliver_return", "vendor_name": "华夏", "product_name": "牛腱",
                 "product_code": "P1", "process_name": "套袋", "order_code": "WW1"}]

    monkeypatch.setattr(bm.snapshots, "has_configured_blacklake", fake_configured)
    monkeypatch.setattr(bm, "_has_full_finance_access", fake_no_finance)
    monkeypatch.setattr(bm.ops_store, "load_invoicing_detail", fake_invoicing)
    monkeypatch.setattr(bm.ops_store, "load_outsource_tasks", fake_outsource_tasks)
    monkeypatch.setattr(bm.ops_store, "load_outsource_movements", fake_outsource_moves)

    inv_ans = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("invoicing_detail", date(2026, 12, 1), date(2026, 12, 25)))
    assert inv_ans.status == "answered"
    assert "99999.99" not in inv_ans.text
    assert "12345.67" not in inv_ans.text
    assert inv_ans.chart_config is not None
    assert inv_ans.chart_config["option"]["yAxis"]["name"] == "行"

    os_ans = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("outsource", date(2026, 12, 1), date(2026, 12, 25)))
    assert os_ans.status == "answered"
    assert "88888" not in os_ans.text
    assert "66666" not in os_ans.text
    assert os_ans.chart_config is not None
    assert "包" in os_ans.chart_config["title"]


@pytest.mark.asyncio
async def test_process_good_chart_never_mixes_units():
    rows = [
        {"process_name": "出料", "unit": "KG", "good_qty": Decimal("1000")},
        {"process_name": "修毛", "unit": "KG", "good_qty": Decimal("800")},
        {"process_name": "气调", "unit": "盒", "good_qty": Decimal("500")},
        {"process_name": "包装", "unit": "袋", "good_qty": Decimal("300")},
    ]
    chart = bm._process_good_chart(rows, "各工序良品产量")
    assert chart is not None
    assert chart["option"]["yAxis"]["name"] == "KG"
    assert chart["option"]["xAxis"]["data"] == ["出料", "修毛"]
    assert chart["option"]["series"][0]["data"] == [1000.0, 800.0]


@pytest.mark.asyncio
async def test_purchase_requirement_and_process_task_charts(monkeypatch):
    async def fake_configured(_fid):
        return True

    async def fake_no_finance(_req, _fid):
        return False

    async def fake_prs(_fid):
        return [
            {"req_code": "PR1:1", "product_code": "M1", "product_name": "牛腱", "unit": "KG",
             "req_qty": Decimal("100"), "lack_qty": Decimal("40"), "arrival_plan_date": "2026-12-30"},
            {"req_code": "PR1:2", "product_code": "M2", "product_name": "牛腩", "unit": "KG",
             "req_qty": Decimal("200"), "lack_qty": Decimal("80"), "arrival_plan_date": "2026-12-31"},
        ]

    async def fake_tasks(_fid, _s, _e):
        return [
            {"process_name": "气调", "process_status": "completed", "output_salary": Decimal("1234.56")},
            {"process_name": "出料", "process_status": "in_progress", "output_salary": Decimal("567.89")},
            {"process_name": "包装", "process_status": "not_started", "output_salary": Decimal("0")},
        ]

    monkeypatch.setattr(bm.snapshots, "has_configured_blacklake", fake_configured)
    monkeypatch.setattr(bm, "_has_full_finance_access", fake_no_finance)
    monkeypatch.setattr(bm.ops_store, "load_purchase_requirements", fake_prs)
    monkeypatch.setattr(bm.ops_store, "load_process_tasks", fake_tasks)

    pr_ans = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("purchase_requirement", date(2026, 12, 1), date(2026, 12, 25)))
    assert pr_ans.status == "answered"
    assert "待补/待下单" in pr_ans.text
    assert pr_ans.chart_config is not None
    assert "KG" in pr_ans.chart_config["title"]

    tk_ans = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("process_task", date(2026, 12, 1), date(2026, 12, 25)))
    assert tk_ans.status == "answered"
    assert "1234.56" not in tk_ans.text
    assert tk_ans.chart_config is not None
    assert tk_ans.chart_config["type"] == "pie"


@pytest.mark.asyncio
async def test_partner_price_and_ar_document_allowed_with_finance(monkeypatch):
    async def fake_configured(_fid):
        return True

    async def fake_yes_finance(_req, _fid):
        return True

    async def fake_prices(_fid):
        return [
            {"partner_type": "customer", "partner_name": "叮咚", "product_code": "P1",
             "product_name": "牛肋条", "price": Decimal("22.70"), "last_price": Decimal("22.70")},
        ]

    async def fake_ar_docs(_fid):
        return [
            {"doc_type": "receipt", "doc_no": "SK1", "customer_name": "客户A", "amount": Decimal("1000.00")},
            {"doc_type": "receipt", "doc_no": "SK2", "customer_name": "客户B", "amount": Decimal("2500.00")},
            {"doc_type": "receivable", "doc_no": "YS1", "customer_name": "胖东来",
             "overdue_status": "overdue", "overdue_days": Decimal("65"), "pending_amount": Decimal("136084.00")},
        ]

    monkeypatch.setattr(bm.snapshots, "has_configured_blacklake", fake_configured)
    monkeypatch.setattr(bm, "_has_full_finance_access", fake_yes_finance)
    monkeypatch.setattr(bm.ops_store, "load_partner_prices", fake_prices)
    monkeypatch.setattr(bm.ops_store, "load_ar_documents", fake_ar_docs)

    pp = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("partner_price", date(2026, 12, 1), date(2026, 12, 25)))
    assert pp.status == "answered"
    assert "22.70" in pp.text

    ar = await bm.answer(SimpleNamespace(), "LIUSHANMEN", bm.MetricQuery("ar_document", date(2026, 12, 1), date(2026, 12, 25)))
    assert ar.status == "answered"
    assert "136084.00" in ar.text
    assert ar.chart_config is not None
    assert ar.chart_config["option"]["yAxis"]["name"] == "元"
    assert ar.chart_config["biMeta"]["metric"] == "ar_document"
    assert ar.chart_config["biMeta"]["summaryKpis"]
    assert ar.chart_config["biMeta"]["drillPromptTemplate"]


@pytest.mark.asyncio
async def test_bi_meta_unit_options_and_executive_option_features():
    rows = [
        {"process_name": "出料", "unit": "KG", "good_qty": Decimal("1000")},
        {"process_name": "修毛", "unit": "KG", "good_qty": Decimal("800")},
        {"process_name": "切片", "unit": "KG", "good_qty": Decimal("600")},
        {"process_name": "气调", "unit": "盒", "good_qty": Decimal("500")},
        {"process_name": "封口", "unit": "盒", "good_qty": Decimal("400")},
    ]
    chart = bm._process_good_chart(rows, "各工序良品产量", period_label="2026-12")
    assert chart is not None
    meta = chart["biMeta"]
    assert meta["unit"] == "KG"
    assert meta["period"] == "2026-12"
    assert [u["unit"] for u in meta["unitOptions"]] == ["KG", "盒"]
    assert meta["canSwitchTypes"] == ["bar", "horizontalBar", "line", "pie"]
    assert chart["option"]["series"][0]["markLine"]["data"][0]["type"] == "average"
    assert chart["option"]["series"][0]["markPoint"]["data"][0]["type"] == "max"

    many_cats = [f"P{i}" for i in range(10)]
    many_vals = [float(100 - i * 5) for i in range(10)]
    wide = bm._bar_chart("宽维度", many_cats, [("产量", many_vals, None)], y_name="KG", show_avg=True)
    assert wide is not None
    assert "dataZoom" in wide["option"]
    assert any(z["type"] == "slider" for z in wide["option"]["dataZoom"])


@pytest.mark.asyncio
async def test_publish_sql_uses_contiguous_param_placeholders():
    import json
    import re
    from datetime import datetime, timezone

    class FakeConn:
        def __init__(self):
            self.many_calls = []
            self.exec_calls = []

        async def fetchrow(self, _sql, *_args):
            return None

        async def execute(self, sql, *args):
            self.exec_calls.append((sql, args))

        async def executemany(self, sql, rows):
            self.many_calls.append((sql, list(rows)))

    now = datetime(2026, 12, 26, 0, 17, tzinfo=timezone.utc)
    cases = [
        (
            "purchase_requirement",
            [{
                "reqCode": "PR1:1", "createdDate": "2026-12-22", "productCode": "M1",
                "approveStatus": "1", "lackStatus": "shortage", "reqQty": "500", "lackQty": "10",
            }],
        ),
        (
            "bom_item",
            [{
                "bomId": "B1", "updatedDate": "2026-12-22", "parentProductCode": "P1",
                "childProductCode": "M1", "unitQty": "2.5",
            }],
        ),
    ]
    for dataset, payload in cases:
        conn = FakeConn()
        snap = {
            "id": 100,
            "dataset": dataset,
            "collected_at": now,
            "payload": json.dumps(payload),
            "row_count": len(payload),
        }
        await etl._publish(conn, "LIUSHANMEN", snap)
        assert len(conn.many_calls) == 1
        sql, rows = conn.many_calls[0]
        assert len(rows) == 1
        arity = len(rows[0])
        _, _, cols, _ = etl._SPECS[dataset]
        assert arity == 1 + len(cols) + 2
        placeholders = sorted({int(m) for m in re.findall(r"\$(\d+)", sql)})
        assert placeholders == list(range(1, arity + 1)), f"{dataset}: {placeholders} vs 1..{arity}"
