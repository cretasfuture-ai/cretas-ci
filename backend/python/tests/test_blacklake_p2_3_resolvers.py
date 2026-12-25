"""P2.3 unit tests for extended Blacklake Q&A metrics, keyword filtering, and unified prompt rules."""
from datetime import date, datetime, timezone
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from ai.matcher import qwen4_unified
from smartbi.services.factory_charts import blacklake_metric, cost_scope


@pytest.mark.asyncio
async def test_stock_keyword_filtering_and_negative_count(monkeypatch):
    monkeypatch.setattr(blacklake_metric.snapshots, "has_configured_blacklake", AsyncMock(return_value=True))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_stock_balance", AsyncMock(return_value=[
        {
            "as_of_date": date(2026, 12, 25),
            "product_code": "P001",
            "product_name": "冷冻鸭腿",
            "warehouse_code": "W1",
            "warehouse_name": "原料冷库",
            "unit": "KG",
            "quantity": Decimal("-12.5"),
            "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc),
        },
        {
            "as_of_date": date(2026, 12, 25),
            "product_code": "P002",
            "product_name": "卤猪舌",
            "warehouse_code": "W2",
            "warehouse_name": "成品库",
            "unit": "盒",
            "quantity": Decimal("500"),
            "snapshot_collected_at": datetime(2026, 12, 25, 0, 4, tzinfo=timezone.utc),
        },
    ]))
    ans = await blacklake_metric.answer(
        None, "LIUSHANMEN", blacklake_metric.MetricQuery("stock", date(2026, 12, 25), date(2026, 12, 25), keyword="鸭腿")
    )
    assert ans.status == "answered"
    assert "冷冻鸭腿" in ans.text
    assert "负库存异常 1 条" in ans.text
    assert "卤猪舌" not in ans.text

    miss = await blacklake_metric.answer(
        None, "LIUSHANMEN", blacklake_metric.MetricQuery("stock", date(2026, 12, 25), date(2026, 12, 25), keyword="不存在的料")
    )
    assert miss.status == "no_data"
    assert "未找到包含「不存在的料」" in miss.text


@pytest.mark.asyncio
async def test_stock_movement_partner_ledger_process_cost_and_overview(monkeypatch):
    monkeypatch.setattr(blacklake_metric.snapshots, "has_configured_blacklake", AsyncMock(return_value=True))
    monkeypatch.setattr(blacklake_metric.snapshots, "load_external_production", AsyncMock(return_value=None))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_stock_movements", AsyncMock(return_value=[
        {"direction": "入库", "unit": "盒", "quantity": Decimal("120"), "order_count": 3, "product_name": "卤猪舌", "warehouse_name": "成品库", "biz_type": "成品入库"},
        {"direction": "出库", "unit": "KG", "quantity": Decimal("45"), "order_count": 2, "product_name": "生猪舌", "warehouse_name": "原料库", "biz_type": "生产领料"},
    ]))
    mv = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("stock_movement", date(2026, 12, 18), date(2026, 12, 25)))
    assert mv.status == "answered"
    assert "入库 120 盒" in mv.text
    assert "出库 45 KG" in mv.text

    # Denied finance access hides partner_ledger and process_cost
    monkeypatch.setattr(cost_scope, "resolve_cost_scope", AsyncMock(return_value=SimpleNamespace(is_full=False)))
    denied_pl = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("partner_ledger", date(2026, 12, 25), date(2026, 12, 25), keyword="vendor"))
    denied_pc = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("process_cost", date(2026, 12, 18), date(2026, 12, 25)))
    assert denied_pl.status == "denied"
    assert denied_pc.status == "denied"

    # Full finance access returns structured answers
    monkeypatch.setattr(cost_scope, "resolve_cost_scope", AsyncMock(return_value=SimpleNamespace(is_full=True)))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_partner_ledger", AsyncMock(return_value=[
        {"as_of_date": date(2026, 12, 25), "partner_type": "vendor", "partner_code": "V1", "partner_name": "甲供应商",
         "pending_invoice_amount": None, "pending_amount": Decimal("8800.50")},
        {"as_of_date": date(2026, 12, 25), "partner_type": "customer", "partner_code": "C1", "partner_name": "乙客户",
         "pending_invoice_amount": Decimal("5712527.74"), "pending_amount": Decimal("135484.00")},
    ]))
    pl_v = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("partner_ledger", date(2026, 12, 25), date(2026, 12, 25), keyword="vendor"))
    assert pl_v.status == "answered"
    assert "甲供应商" in pl_v.text and "8800.50" in pl_v.text
    assert "乙客户" not in pl_v.text

    monkeypatch.setattr(blacklake_metric.ops_store, "load_process_costs", AsyncMock(return_value=[
        {"process_name": "气调", "labor_amount": Decimal("12000.00"), "duration_seconds": 36000, "product_name": "卤猪舌", "product_code": "P2"},
        {"process_name": "包装", "labor_amount": Decimal("5400.00"), "duration_seconds": 18000, "product_name": "卤猪舌", "product_code": "P2"},
    ]))
    pc = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("process_cost", date(2026, 12, 18), date(2026, 12, 25)))
    assert pc.status == "answered"
    assert "气调 12000.00 元" in pc.text
    assert pc.text.index("气调") < pc.text.index("包装")

    # Overview runs without sensitive amounts
    monkeypatch.setattr(blacklake_metric.ops_store, "load_work_orders", AsyncMock(return_value=[]))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_finished_receipts", AsyncMock(return_value=[]))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_stock_balance", AsyncMock(return_value=[]))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_purchase_orders", AsyncMock(return_value=[]))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_sale_orders", AsyncMock(return_value=[]))
    monkeypatch.setattr(blacklake_metric.ops_store, "load_bom_items", AsyncMock(return_value=[]))
    ov = await blacklake_metric.answer(None, "LIUSHANMEN", blacklake_metric.MetricQuery("overview", date(2026, 12, 18), date(2026, 12, 25)))
    assert ov.status == "answered"
    assert "5712527.74" not in ov.text and "8800.50" not in ov.text


def test_unified_prompt_distinguishes_diagnostic_ambiguous_and_ar_po():
    prompt = qwen4_unified.UNIFIED_SYSTEM_PROMPT
    assert "异常原因" in prompt or "跨维诊断" in prompt
    assert "那个超期的单子" in prompt
    assert "采购订单" in prompt and "应收" in prompt and "应付" in prompt
