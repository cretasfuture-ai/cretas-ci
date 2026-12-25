"""Regression tests for PR-B SmartBI P0/P1 technical root-cause fixes."""

import io
from types import SimpleNamespace
from unittest.mock import AsyncMock

import httpx
import openpyxl
import pytest

import main
from common import llm_cache, llm_router
from smartbi.api import chat, financial_dashboard
from smartbi.api.insight import compute_quick_summary
from smartbi.services.pdf_generator import FinancialPDFGenerator
from smartbi.services.structure_detector import StructureDetector
from smartbi.services.upload_summary_rows import summary_rows
import pandas as pd


def _build_xlsx(row_count: int) -> bytes:
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Production"
    ws.append(["日期", "产品名称", "数量", "金额"])
    for idx in range(row_count):
        ws.append([f"2026-12-{(idx % 28) + 1:02d}", f"产品{idx % 5}", 10 + (idx % 7), 100 + idx])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


@pytest.mark.asyncio
async def test_http_exception_preserves_detail_and_reselect_header(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_SECRET", "p0-test-secret")
    monkeypatch.setattr(chat, "_require_owned_upload_id", AsyncMock(return_value=9001))
    monkeypatch.setattr(chat, "_serves_gold_primary", AsyncMock(return_value=True))
    monkeypatch.setattr(chat, "_has_analytics_read_permission", AsyncMock(return_value=True))

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=main.app),
        base_url="http://test",
        headers={
            "X-Internal-Secret": "p0-test-secret",
            "X-Factory-Id": "F006",
            "X-User-Id": "1309",
            "X-User-Role": "factory_super_admin",
        },
    ) as client:
        response = await client.post(
            "/api/chat/general-analysis-stream",
            json={"query": "全表产量合计是多少", "auto_select_upload": True},
        )

    assert response.status_code == 403
    assert response.headers.get("x-smartbi-source") == "reselect"
    body = response.json()
    assert body["success"] is False
    assert body["code"] == "GOLD_UPLOAD_SELECTION_REQUIRED"
    assert body["detail"]["code"] == "GOLD_UPLOAD_SELECTION_REQUIRED"
    assert body["message"] == body["detail"]["message"]


@pytest.mark.asyncio
async def test_structure_detector_falls_back_to_rules_for_1200_row_xlsx_when_llm_busy(monkeypatch):
    monkeypatch.setattr(llm_cache, "cache_get", lambda *args, **kwargs: None)

    async def busy(slot, *args, **kwargs):
        raise llm_router.LocalModelBusy(slot.value, ["model_warming"])

    monkeypatch.setattr(llm_router, "call_chain", busy)
    detector = StructureDetector()
    fake_settings = SimpleNamespace(
        use_llm_first=True,
        structure_detection_confidence_threshold=0.8,
        max_self_correction_rounds=1,
    )
    monkeypatch.setattr(type(detector), "settings", property(lambda self: fake_settings))

    result = await detector.detect(_build_xlsx(1200), sheet_index=0, max_header_rows=10)
    assert result.success is True
    assert result.method == "rule"
    assert result.total_rows == 1201
    assert result.header_row_count == 1
    assert result.data_start_row == 1
    assert [col.name for col in result.columns] == ["日期", "产品名称", "数量", "金额"]


def test_b821_block_dated_subtotals_and_grand_total_are_excluded_from_kpi():
    rows = [
        {"日期": "2026-12-01", "产品": "产品A", "数量": 10, "金额": 100},
        {"日期": "2026-12-02", "产品": "产品A", "数量": 20, "金额": 200},
        {"日期": "2026-12-02", "产品": "小计", "数量": 30, "金额": 300},
        {"日期": "2026-12-03", "产品": "产品B", "数量": 15, "金额": 150},
        {"日期": "2026-12-04", "产品": "产品B", "数量": 25, "金额": 250},
        {"日期": "2026-12-04", "产品": "小计", "数量": 40, "金额": 400},
        {"日期": None, "产品": "合计", "数量": 70, "金额": 700},
    ]
    found = summary_rows(pd.DataFrame(rows))
    assert found.positions == (2, 5, 6)
    assert not found.uncertain

    summary = compute_quick_summary(rows)
    assert summary["rowCount"] == 7
    assert summary["excludedSummaryRowCount"] == 3
    by_name = {col["name"]: col for col in summary["columns"]}
    assert by_name["数量"]["sum"] == 70.0
    assert by_name["金额"]["sum"] == 700.0
    assert "possibleTotalRow" not in by_name["数量"]
    assert "possibleTotalRow" not in by_name["金额"]


def test_b466_prefixed_product_subtotals_and_grand_total_are_excluded_from_kpi():
    rows = [
        {"日期": "2026-12-01", "产品名称": "QA1225-B466-酱卤牛肉", "数量": 50, "金额": 500},
        {"日期": "2026-12-02", "产品名称": "QA1225-B466-酱卤牛肉", "数量": 80, "金额": 800},
        {"日期": "2026-12-02", "产品名称": "QA1225-B466-酱卤牛肉小计", "数量": 130, "金额": 1300},
        {"日期": "2026-12-03", "产品名称": "QA1225-B466-藤椒鸡爪", "数量": 40, "金额": 400},
        {"日期": "2026-12-04", "产品名称": "QA1225-B466-藤椒鸡爪", "数量": 60, "金额": 600},
        {"日期": "2026-12-04", "产品名称": "QA1225-B466-藤椒鸡爪小计", "数量": 100, "金额": 1000},
        {"日期": None, "产品名称": "合计", "数量": 230, "金额": 2300},
    ]
    found = summary_rows(pd.DataFrame(rows))
    assert found.positions == (2, 5, 6)
    assert not found.uncertain

    summary = compute_quick_summary(rows)
    by_name = {col["name"]: col for col in summary["columns"]}
    assert by_name["数量"]["sum"] == 230.0
    assert by_name["金额"]["sum"] == 2300.0
    assert "possibleTotalRow" not in by_name["数量"]
    assert "possibleTotalRow" not in by_name["金额"]


def test_prefixed_subtotal_label_without_matching_group_or_sum_is_kept():
    mismatch_rows = [
        {"日期": "2026-12-01", "产品名称": "酱卤牛肉", "数量": 50, "金额": 500},
        {"日期": "2026-12-02", "产品名称": "酱卤牛肉小计", "数量": 60, "金额": 600},
    ]
    assert not summary_rows(pd.DataFrame(mismatch_rows)).positions

    unrelated_prev = [
        {"日期": "2026-12-01", "产品名称": "藤椒鸡爪", "数量": 50, "金额": 500},
        {"日期": "2026-12-02", "产品名称": "酱卤牛肉小计", "数量": 50, "金额": 500},
    ]
    assert not summary_rows(pd.DataFrame(unrelated_prev)).positions


def test_b705_quarter_pdf_label_and_filename():
    generator = FinancialPDFGenerator()
    assert generator._period_label(2026, "quarter", 10, 12) == "2026年Q4"
    assert financial_dashboard._pdf_period_suffix(2026, "quarter", 10, 12) == ("2026年Q4", "2026_Q4")
    assert financial_dashboard._pdf_period_suffix(2026, "year", 1, 12) == ("2026年度", "2026")
    pdf_bytes = generator.generate(
        chart_images={},
        analysis_results={},
        year=2026,
        period_type="quarter",
        start_month=10,
        end_month=12,
        source_table_name="closure-finance-F006.xlsx",
    )
    assert pdf_bytes.startswith(b"%PDF")
