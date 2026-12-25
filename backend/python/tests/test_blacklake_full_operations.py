"""Unit tests for P2.2 extended Blacklake Gold ETL, Q&A metrics, and operational summary."""
from __future__ import annotations

from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest

from smartbi.gold import external_ops_etl as etl
from smartbi.services import external_ops as ops_store
from smartbi.services import external_production as ep
from smartbi.services.factory_charts import blacklake_metric as svc


def test_etl_row_builders_match_whitelists():
    fr = etl._finished_receipt_rows([{
        "lineId": "1:2", "receiptDate": "2026-12-24", "orderNo": "IN1", "workOrderCode": "GD1",
        "productCode": "P1", "productName": "鸭腿", "warehouseName": "成品仓", "unit": "KG",
        "quantity": "100.5", "costUnitPrice": "12.3", "costAmount": "1236.15",
    }])
    assert fr[0][0] == "1:2" and fr[0][8] == Decimal("100.5")

    sb = etl._stock_balance_rows([{
        "balanceKey": "1:2", "asOfDate": "2026-12-25", "productCode": "P1", "productName": "牛肉",
        "warehouseCode": "001", "warehouseName": "原料仓", "unit": "箱", "quantity": "-3.5",
    }])
    assert sb[0][7] == Decimal("-3.5")

    sm = etl._stock_movement_rows([{
        "movementKey": "k1", "bizDate": "2026-12-24", "direction": "in", "bizType": "成品入库",
        "productCode": "P1", "productName": "鸭腿", "warehouseName": "成品仓", "unit": "KG",
        "quantity": "50", "orderCount": "2", "amount": "600",
    }])
    assert sm[0][8] == Decimal("50") and sm[0][9] == Decimal("2")

    pl = etl._partner_ledger_rows([{
        "partnerKey": "customer:C1", "asOfDate": "2026-12-25", "partnerType": "customer",
        "partnerCode": "C1", "partnerName": "小象", "contractAmount": "0",
        "pendingInvoiceAmount": "1000", "pendingAmount": "500", "settledAmount": "200",
    }])
    assert pl[0][2] == "customer" and pl[0][6] == Decimal("1000")


@pytest.mark.asyncio
async def test_good_finished_falls_back_to_finished_receipt_when_output_has_no_finished_stage():
    fr_rows = [
        {"receipt_date": date(2026, 12, 24), "order_no": "IN1", "work_order_code": None,
         "product_code": "P1", "product_name": "鸭腿", "warehouse_name": "成品仓",
         "unit": "KG", "quantity": Decimal("120.5"), "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc)},
        {"receipt_date": date(2026, 12, 24), "order_no": "IN2", "work_order_code": None,
         "product_code": "P2", "product_name": "牛腩", "warehouse_name": "成品仓",
         "unit": "盒", "quantity": Decimal("40"), "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc)},
    ]
    empty = ep.ExternalProduction(datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc), [])
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=empty)), \
         patch.object(ops_store, "load_finished_receipts", AsyncMock(return_value=fr_rows)):
        ans = await svc.answer(None, "LIUSHANMEN", svc.MetricQuery("good", date(2026, 12, 15), date(2026, 12, 24), "finished"))
    assert ans.status == "answered"
    assert "KG 120.5" in ans.text and "盒 40" in ans.text and "黑湖成品入库单" in ans.text


@pytest.mark.asyncio
async def test_stock_and_orders_qa_metrics_and_full_operational_summary():
    st_rows = [
        {"as_of_date": date(2026, 12, 25), "product_code": "P1", "product_name": "牛肉",
         "warehouse_code": "001", "warehouse_name": "原料仓", "unit": "KG", "quantity": Decimal("-12.5"),
         "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc)},
        {"as_of_date": date(2026, 12, 25), "product_code": "P2", "product_name": "鸭腿",
         "warehouse_code": "002", "warehouse_name": "成品仓", "unit": "箱", "quantity": Decimal("50"),
         "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc)},
    ]
    wo_rows = [
        {"status": "20", "plan_end_date": "2026-12-20"},
        {"status": "10", "plan_end_date": "2026-12-01"},
    ]
    po_rows = [{"status": "已完成"}, {"status": "进行中"}]
    so_rows = [
        {"status": "进行中", "is_overdue": "true", "total_amount": Decimal("1000"), "invoiced_amount": Decimal("200")},
        {"status": "已完成", "is_overdue": "false", "total_amount": Decimal("500"), "invoiced_amount": Decimal("500")},
    ]
    bom_rows = [{"parent_product_code": "CP1"}, {"parent_product_code": "CP1"}, {"parent_product_code": "CP2"}]
    pl_rows = [
        {"partner_type": "customer", "pending_invoice_amount": Decimal("300"), "pending_amount": Decimal("400")},
        {"partner_type": "vendor", "pending_invoice_amount": Decimal("0"), "pending_amount": Decimal("150")},
    ]
    with patch.object(ep, "has_configured_blacklake", AsyncMock(return_value=True)), \
         patch.object(ep, "load_external_production", AsyncMock(return_value=None)), \
         patch.object(ops_store, "load_stock_balance", AsyncMock(return_value=st_rows)), \
         patch.object(ops_store, "load_work_orders", AsyncMock(return_value=wo_rows)), \
         patch.object(ops_store, "load_finished_receipts", AsyncMock(return_value=None)), \
         patch.object(ops_store, "load_purchase_orders", AsyncMock(return_value=po_rows)), \
         patch.object(ops_store, "load_sale_orders", AsyncMock(return_value=so_rows)), \
         patch.object(ops_store, "load_bom_items", AsyncMock(return_value=bom_rows)), \
         patch.object(ops_store, "load_partner_ledger", AsyncMock(return_value=pl_rows)):
        stock_ans = await svc.answer(None, "LIUSHANMEN", svc.MetricQuery("stock", date(2026, 12, 25), date(2026, 12, 25)))
        assert "负库存异常 1 条" in stock_ans.text and "牛肉" in stock_ans.text

        po_ans = await svc.answer(None, "LIUSHANMEN", svc.MetricQuery("purchase_order", date(2026, 12, 1), date(2026, 12, 25)))
        assert "共 2 单" in po_ans.text and "不含敏感单价" in po_ans.text

        so_ans = await svc.answer(None, "LIUSHANMEN", svc.MetricQuery("sale_order", date(2026, 12, 1), date(2026, 12, 25)))
        assert "逾期 1 单" in so_ans.text and "不含敏感金额" in so_ans.text

        summary = await svc.operational_summary("LIUSHANMEN", date(2026, 12, 1), date(2026, 12, 25))
        assert summary.status == "answered"
        assert summary.work_orders["completionRatePct"] == "50"
        assert summary.inventory["negativeRows"] == 1
        assert summary.procurement["openCount"] == 1
        assert summary.sales_fulfillment["totalAmount"] == "1500"
        assert summary.bom == {"itemCount": 3, "parentCount": 2}
        assert summary.partner_ledger["vendorPendingPaymentAmount"] == "150"
