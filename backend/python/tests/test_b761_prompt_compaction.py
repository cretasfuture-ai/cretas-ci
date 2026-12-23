"""Offline contracts for B761 dynamic insight-prompt compaction."""

from smartbi.services.insights.prompt_builder import _join_context_blocks


def test_compaction_keeps_identical_fact_lines_from_different_sources():
    prompt = _join_context_blocks(
        "## 数据概览\n- 数据行数: 12\n- 收入: 总计=100.00\n样本数据: A",
        "## 财务口径\n- 收入: 总计=100.00\n- 毛利率: 30.00%\n引用: 财务表",
        "",
        "## 知识依据\n- 毛利率: 30.00%\n- 行业区间: 15-35%\n引用: KB-42",
    )

    assert prompt.count("- 收入: 总计=100.00") == 2
    assert prompt.count("- 毛利率: 30.00%") == 2
    for fact in ("数据行数: 12", "行业区间: 15-35%", "引用: 财务表", "引用: KB-42", "样本数据: A"):
        assert fact in prompt
    assert "\n\n\n" not in prompt


def test_compaction_reduces_repeated_context_without_touching_unique_text():
    repeated = "- 日期: 2026-10\n- 收入: 总计=100.00\n- 订单数: 8"
    unique = "- 成本: 总计=60.00\n权限: 仅限F006\n引述: 原始Excel"
    compact = _join_context_blocks(repeated, unique, repeated)

    assert len(compact) < len(repeated + "\n\n" + unique + "\n\n" + repeated)
    for fact in ("日期: 2026-10", "收入: 总计=100.00", "订单数: 8", "成本: 总计=60.00", "权限: 仅限F006", "引述: 原始Excel"):
        assert fact in compact
