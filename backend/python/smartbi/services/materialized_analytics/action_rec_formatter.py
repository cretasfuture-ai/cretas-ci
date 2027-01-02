"""Neutral deterministic action text and measure aggregation helpers."""
from __future__ import annotations


def format_action_rec(object_target: str, benefit_range: str, prerequisite: str, timeline: str) -> str:
    return f"建议: 针对【{object_target}】{benefit_range} (前置: {prerequisite}, {timeline}完成)"


def format_data_insufficient(needed: str, next_action: str | None = None) -> str:
    """Honest factory-neutral wording when a template lacks sufficient data."""
    return f"数据不足: {needed}。下一步: {next_action or '补充数据来源'}。"


def aggregation_for_measure(col: str | None) -> str:
    if not col:
        return "sum"
    if any(token in col for token in ("率", "比率", "占比", "百分比", "星级", "评分", "客单价", "人均")):
        return "avg"
    return "sum"


def measure_unit(col: str | None) -> str:
    if not col:
        return ""
    if any(token in col for token in ("星级", "评分", "分数", "得分")):
        return "分"
    if any(token in col for token in ("率", "比率", "占比", "百分比")):
        return "%"
    return "元" if any(token in col for token in ("金额", "营收", "销售额", "营业额", "成本")) else ""
