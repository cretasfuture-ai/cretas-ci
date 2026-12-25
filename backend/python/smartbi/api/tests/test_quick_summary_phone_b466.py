"""B466 regression tests: phone / PRC mobile columns must not be summed as KPI measures."""
from __future__ import annotations

import pytest

from smartbi.api.insight import compute_quick_summary
from smartbi.services.field_classifier import classify_column, infer_agg_strategy, is_phone_or_id_column


def _by_name(summary: dict) -> dict[str, dict]:
    return {col["name"]: col for col in summary["columns"]}


def test_b466_phone_column_not_summed_while_quantity_and_amount_summed():
    """QA1225-B466-subtotal.xlsx shape: 联系电话 as float64 + real quantity/amount + subtotal row."""
    rows = [
        {"客户": "A", "联系电话": 13800138001.0, "数量": 50, "金额": 500},
        {"客户": "B", "联系电话": 13800138002.0, "数量": 60, "金额": 600},
        {"客户": "C", "联系电话": 13800138003.0, "数量": 70, "金额": 700},
        {"客户": "D", "联系电话": 13800138004.0, "数量": 50, "金额": 500},
        {"客户": "合计", "联系电话": None, "数量": 230, "金额": 2300},
    ]

    summary = compute_quick_summary(rows)
    cols = _by_name(summary)

    assert cols["数量"]["sum"] == pytest.approx(230.0)
    assert cols["金额"]["sum"] == pytest.approx(2300.0)
    assert cols["数量"]["aggStrategy"] == "sum"
    assert cols["金额"]["aggStrategy"] == "sum"

    phone = cols["联系电话"]
    assert phone["aggStrategy"] == "none"
    assert phone["semanticType"] == "id"
    assert phone["sum"] is None
    assert phone["mean"] is None
    assert phone["min"] is None
    assert phone["max"] is None
    assert "sparkline" not in phone


def test_b466_unnamed_prc_mobile_column_excluded_from_summation():
    """Even without a phone header keyword, 11-digit PRC mobile values must not be summed."""
    rows = [
        {"col1": 13912345678.0, "数量": 10},
        {"col1": 18600001111.0, "数量": 20},
        {"col1": 15099998888.0, "数量": 30},
    ]

    cols = _by_name(compute_quick_summary(rows))

    assert cols["数量"]["sum"] == pytest.approx(60.0)
    assert cols["col1"]["aggStrategy"] == "none"
    assert cols["col1"]["semanticType"] == "id"
    assert cols["col1"]["sum"] is None
    assert cols["col1"]["mean"] is None
    assert cols["col1"]["min"] is None
    assert cols["col1"]["max"] is None


def test_b466_measure_keyword_protects_large_numeric_revenue():
    """Strong measure columns (e.g. 营业额) remain summable even with 11-digit integer values."""
    rows = [
        {"营业额": 13800138001.0},
        {"营业额": 13800138002.0},
    ]
    assert is_phone_or_id_column("营业额", [r["营业额"] for r in rows]) is False
    cols = _by_name(compute_quick_summary(rows))
    assert cols["营业额"]["sum"] == pytest.approx(27600276003.0)
    assert cols["营业额"]["aggStrategy"] == "sum"


def test_b466_field_classifier_treats_phone_as_id_dimension():
    res = classify_column("联系电话", inferred_dtype="NUMERIC")
    assert res["is_measure"] is False
    assert res["is_dimension"] is True
    assert res["semantic_type"] == "id"
    assert infer_agg_strategy("联系电话", res["semantic_type"], res["is_measure"]) == "none"
