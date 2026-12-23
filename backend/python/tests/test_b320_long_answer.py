import pandas as pd
import pytest

from smartbi.services.general_analysis_grounding import _count_group_level, reconcile_free_answer
from smartbi.services.row_level_qa import (
    ExecResult, execute_plan, reconcile_answer_with_totals, strip_code_separators, validate_plan,
)


@pytest.mark.parametrize("locale,statement,unit", [
    ("zh-CN", "共有 **5 趟** 未登记。", "趟"),
    ("en-US", "Total: 5 records.", "records"),
    ("it-IT", "In tutto 5 registrazioni.", "registrazioni"),
])
def test_verified_total_is_the_only_version(locale, statement, unit):
    frame = pd.DataFrame({"状态": ["缺失", "缺失", "齐全"]})
    result = ExecResult([unit], [[2]], 3, 2, mode="aggregate",
                        filters_desc=["状态 == 缺失"], metric_functions={unit: "count"})
    answer = "## A\n" + statement + "\n## B\nOK"
    expected = answer.replace("5", "2")
    assert reconcile_free_answer(answer, frame, locale, result=result) == (expected, True)
    assert reconcile_free_answer(expected, frame, locale, result=result) == (expected, False)
    assert reconcile_free_answer(answer, frame, locale) == (answer, False)


@pytest.mark.parametrize("body,expected", [
    ("总计：上海2趟。", None),
    ("共有2趟来自上海。", None),
    ("共有8趟来自上海。", None),
    ("共有2趟未登记。", None),
    ("共有5趟。", "共有8趟。"),
    ("共有5趟，其中上海2趟。", "共有8趟，其中上海2趟。"),
])
def test_filtered_aggregate_count_scope(body, expected):
    frame = pd.DataFrame({"月份": [5] * 8 + [6], "城市": ["上海"] * 2 + ["北京"] * 7})
    result = ExecResult(["趟"], [[8]], 9, 8, mode="aggregate", filters_desc=["月份 == 5"],
                        metric_functions={"趟": "count"}, totals={"趟": 8}, asks_total=True)
    checked, appended = reconcile_answer_with_totals(body, result)
    assert appended and checked.startswith(body + "\n\n") and "全表 趟 = 8。" in checked
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if expected is None else (expected, True))


def test_verified_group_keeps_chart_warning_without_second_answer():
    frame = pd.DataFrame({"车间": ["甲", "甲", "乙"]})
    answer, changed = reconcile_free_answer(
        "甲车间有5条记录。", frame, "zh-CN", query="各车间有多少条记录？",
        full_source=True, missing_chart=True,
    )
    assert changed
    assert answer == "甲车间有2条记录。\n\n源表缺少可绘制所问指标的数据，本次未出图。"


@pytest.mark.parametrize("locale,unit,statement", [
    ("zh-CN", "趟", "共有 **5 趟**。"),
    ("zh-CN", "趟", "总计：5趟。"),
    ("zh-CN", "趟", "总计: **5 趟**。"),
    ("en-US", "records", "Total: 5 records."),
    ("it-IT", "registrazioni", "In tutto 5 registrazioni."),
])
def test_grouped_total_through_chat_verification(locale, unit, statement):
    frame = pd.DataFrame({"车间": ["甲", "甲", "乙"]})
    plan = validate_plan({"group_by": ["车间"], "metrics": [{"name": unit, "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按车间统计，一共多少趟？")
    assert result.asks_total and result.totals == {unit: 3}
    expected = "## A\n" + statement.replace("5", "3") + "\n## B\nOK"
    missing = "## B\nOK"
    for body in ("## A\n" + statement + "\n## B\nOK", expected, missing):
        checked, appended = reconcile_answer_with_totals(body, result, locale=locale)
        assert appended and checked.startswith(body + "\n\n")
        checked, _ = strip_code_separators(checked, result)
        actual = reconcile_free_answer(checked, frame, locale, result=result)
        if body == missing:
            assert actual == (checked, False)
        else:
            assert actual == (expected, True)


@pytest.mark.parametrize("body,expected", [
    ("共有5条。", "共有3条。"),
    ("共有5条记录。", "共有3条记录。"),
    ("共有3条记录。", "共有3条记录。"),
    ("共有2条记录未登记。", None),
])
def test_grouped_record_count_suffix(body, expected):
    frame = pd.DataFrame({"车间": ["甲", "甲", "乙"]})
    plan = validate_plan({"group_by": ["车间"], "metrics": [{"name": "条记录", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按车间统计，一共多少条记录？")
    assert result.asks_total and result.totals == {"条记录": 3}
    checked, appended = reconcile_answer_with_totals(body, result, locale="zh-CN")
    assert appended and checked.startswith(body + "\n\n") and "全表 条记录 = 3。" in checked
    checked, _ = strip_code_separators(checked, result)
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if expected is None else (expected, True))


def test_markdown_group_with_count_suffix():
    assert _count_group_level("## 上海（共2趟）", {"上海"}, None) == 2
    for label in ("**上海**", "__上海__"):
        for count in ("（共2趟）", "(共2趟)"):
            assert _count_group_level(f"## {label}{count}", {"上海"}, None) == 2
    for label in ("**南京**", "**上海市**", "**上海", "上海**", "*上海**", "**上海*"):
        assert _count_group_level(f"## {label}（共2趟）", {"上海"}, None) is None
    for count in ("共 2趟", "共2 趟", "共 2 趟"):
        assert _count_group_level(f"## 上海（{count}）", {"上海"}, None) == 2
    assert _count_group_level("## 南京（共2趟）", {"上海"}, None) is None
    assert _count_group_level("## 上海（共2趟待核实）", {"上海"}, None) is None
    assert _count_group_level("## 南京（共2趟，占25%）", {"上海"}, None) is None
    assert _count_group_level("## 上海（共2趟，占25）", {"上海"}, None) is None


def test_markdown_dimension_detail_group_level():
    assert _count_group_level("## 城市：上海（明细）", {"上海"}, None, {"城市"}) == 2
    assert _count_group_level("## 1. 上海（明细）", {"上海"}, None, {"城市"}) == 2
    assert _count_group_level("## 1. 上海（共2趟）", {"上海"}, None, {"城市"}) == 2
    assert _count_group_level("## 1. 上海（共2趟）", {"1. 上海"}, None, {"城市"}) == 2


@pytest.mark.parametrize("body, expected", [
    ("共有5条记录，其中甲2条。", "共有8条记录，其中甲2条。"),
    ("共有5条记录,甲2条、乙6条。", "共有8条记录,甲2条、乙6条。"),
    ("共有2条记录未登记，其中甲1条。", None),
    ("共有2条记录，甲2条。", None),
])
def test_grouped_record_count_with_breakdown(body, expected):
    frame = pd.DataFrame({"车间": ["甲"] * 2 + ["乙"] * 6})
    plan = validate_plan({"group_by": ["车间"], "metrics": [{"name": "条记录", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按车间统计，一共多少条记录？")
    checked, appended = reconcile_answer_with_totals(body, result, locale="zh-CN")
    assert appended and checked.startswith(body + "\n\n") and "全表 条记录 = 8。" in checked
    checked, _ = strip_code_separators(checked, result)
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if expected is None else (expected, True))


@pytest.mark.parametrize("separator", ["；", ";"])
def test_grouped_total_before_semicolon_keeps_following_detail(separator):
    frame = pd.DataFrame({"城市": ["上海", "上海", "北京"]})
    plan = validate_plan({"group_by": ["城市"], "metrics": [{"name": "趟", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按城市统计，一共多少趟？")
    checked, appended = reconcile_answer_with_totals(f"共有5趟{separator}其中上海2趟。", result)
    assert appended and "全表 趟 = 3。" in checked
    checked, _ = strip_code_separators(checked, result)
    assert reconcile_free_answer(checked, frame, "zh-CN", result=result) == (
        f"共有3趟{separator}其中上海2趟。", True,
    )


@pytest.mark.parametrize("separator", ["，", ","])
@pytest.mark.parametrize("detail", [
    "其中上海2趟", "上海2趟、北京6趟", "北京6趟，上海2趟", "分布在2个城市", "分布在 2 个城市",
])
def test_grouped_total_before_comma_keeps_breakdown(separator, detail):
    frame = pd.DataFrame({"城市": ["上海"] * 2 + ["北京"] * 6})
    plan = validate_plan({"group_by": ["城市"], "metrics": [{"name": "趟", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按城市统计，一共多少趟？")
    checked, appended = reconcile_answer_with_totals(f"共有5趟{separator}{detail}。", result)
    assert appended and "全表 趟 = 8。" in checked
    checked, _ = strip_code_separators(checked, result)
    assert reconcile_free_answer(checked, frame, "zh-CN", result=result) == (
        f"共有8趟{separator}{detail}。", True,
    )


@pytest.mark.parametrize("body", [
    "共有2趟，未登记2趟。",
    "共有2趟，分布在2个城市。",
    "共有2趟，分布在1个状态。",
    "共有2趟，分布在2个状态且未登记。",
    "共有未登记的2趟，分布在2个状态。",
    "共有2趟，未登记1趟、已登记2趟。",
    "共有2趟，未登记2趟、未登记2趟。",
    "共有2趟，未登记2趟、已登记1件。",
    "共有2趟，未登记2趟、已登记1趟未审核。",
    "共有2趟未登记，其中上海1趟。",
    "共有未登记的2趟,其中上海1趟。",
    "共有2趟未登记；其余已登记。",
    "共有 2 趟未登记。",
    "共有未登记的 **2 趟**。",
    "总计：未登记的2趟。",
    "总计: 2趟未登记。",
    "共有 3 趟未登记。",
])
def test_subset_count_cannot_replace_grouped_source_total(body):
    frame = pd.DataFrame({"状态": ["未登记", "未登记", "已登记"]})
    plan = validate_plan({"group_by": ["状态"], "metrics": [{"name": "趟", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按状态统计，一共多少趟？")
    checked, appended = reconcile_answer_with_totals(body, result)
    assert appended and checked.startswith(body) and "全表 趟 = 3。" in checked
    checked, _ = strip_code_separators(checked, result)
    assert reconcile_free_answer(checked, frame, "zh-CN", result=result) == (checked, False)


@pytest.mark.parametrize("body,expected", [
    ("## 上海\n共有2趟。", None),
    ("## __上海__\n共有2趟。", None),
    ("## _上海_\n共有2趟。", None),
    ("## _上海_\n### 总览\n共有2趟。\n## 总览\n共有5趟。",
     "## _上海_\n### 总览\n共有2趟。\n## 总览\n共有8趟。"),
    ("## _上海_\n共有2趟。\n# 总览\n共有5趟。", "## _上海_\n共有2趟。\n# 总览\n共有8趟。"),
    ("_上海_\n共有5趟。", "_上海_\n共有8趟。"),
    ("上海：\n_已核对_\n共有2趟。", None),
    ("## 城市：__上海__：明细\n共有2趟。", None),
    ("## 核对对象：上海\n总计：5趟。", "## 核对对象：上海\n总计：8趟。"),
    ("## 1. 地区：上海：明细\n总计：5趟。", "## 1. 地区：上海：明细\n总计：8趟。"),
    ("## 1. 城市：上海：明细\n总计：2趟。", None),
    ("1. __上海__\n   - __明细__\n共有2趟。\n2. __总览__\n共有5趟。",
     "1. __上海__\n   - __明细__\n共有2趟。\n2. __总览__\n共有8趟。"),
    ("## 1. __上海__\n### 总览\n共有2趟。\n## __总览__\n共有5趟。",
     "## 1. __上海__\n### 总览\n共有2趟。\n## __总览__\n共有8趟。"),
    ("## 1. 上海\n共有2趟。", None),
    ("## 1. 上海（明细）\n共有2趟。", None),
    ("## 上海明细\n总计：2趟", None),
    ("## 1. **上海**明细\n总计：2趟", None),
    ("## 1. 城市：**上海**明细\n### 总览\n总计：2趟\n## 总览\n总计：5趟",
     "## 1. 城市：**上海**明细\n### 总览\n总计：2趟\n## 总览\n总计：8趟"),
    ("## 南京明细\n总计：5趟", "## 南京明细\n总计：8趟"),
    ("## 地区：上海明细\n总计：5趟", "## 地区：上海明细\n总计：8趟"),
    ("## 城市：上海市明细\n总计：5趟", "## 城市：上海市明细\n总计：8趟"),
    ("## 上海（明细）\n总计：2趟", None),
    ("## 上海(明细)\n总计：2趟", None),
    ("## 1. **上海**(明细)\n总计：2趟", None),
    ("## 1. 城市：**上海**(明细)\n### 总览\n总计：2趟\n## 总览\n总计：5趟",
     "## 1. 城市：**上海**(明细)\n### 总览\n总计：2趟\n## 总览\n总计：8趟"),
    ("## 南京(明细)\n总计：5趟", "## 南京(明细)\n总计：8趟"),
    ("## 地区：上海(明细)\n总计：5趟", "## 地区：上海(明细)\n总计：8趟"),
    ("## 上海(明细）\n总计：5趟", "## 上海(明细）\n总计：8趟"),
    ("## 上海（明细)\n总计：5趟", "## 上海（明细)\n总计：8趟"),
    ("## 1. 城市：上海（明细）\n共2趟", None),
    ("## 1. 城市：上海（明细）\n共有2趟", None),
    ("## （1）城市：上海（明细）\n共有2趟\n## 总览\n共有5趟",
     "## （1）城市：上海（明细）\n共有2趟\n## 总览\n共有8趟"),
    ("## 1. 地区：上海（明细）\n共有5趟", "## 1. 地区：上海（明细）\n共有8趟"),
    ("## 1. 城市：上海市（明细）\n共有5趟", "## 1. 城市：上海市（明细）\n共有8趟"),
    ("## 1. 上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有5趟。",
     "## 1. 上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 核对对象：1. 上海（明细）\n共有5趟。", "## 核对对象：1. 上海（明细）\n共有8趟。"),
    ("## 1、**上海**\n### 明细\n共有2趟。", None),
    ("## （1）上海\n共有2趟。\n## 2. 总览\n共有5趟。", "## （1）上海\n共有2趟。\n## 2. 总览\n共有8趟。"),
    ("## 1. 上海总览\n共有5趟。", "## 1. 上海总览\n共有8趟。"),
    ("## 城市：上海\n\n### 明细\n共有2趟。", None),
    ("## 上海：明细\n共有2趟。", None),
    ("## 上海：明细\n总计：2趟", None),
    ("## 上海（明细）\n总计：2趟", None),
    ("## 上海（明细）\n共有2趟。", None),
    ("## 城市：**上海**（明细）\n共有2趟。", None),
    ("## 1. 城市：**上海**（明细）\n共有2趟。\n## 总览\n共有5趟。",
     "## 1. 城市：**上海**（明细）\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 地区：**上海**（明细）\n共有5趟。", "## 地区：**上海**（明细）\n共有8趟。"),
    ("## 1. **上海**（明细）\n共有2趟。", None),
    ("## 城市：上海（明细）\n共有2趟。", None),
    ("## 城市：上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有5趟。",
     "## 城市：上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 核对对象：上海（明细）\n共有5趟。", "## 核对对象：上海（明细）\n共有8趟。"),
    ("## 城市：上海总览（明细）\n共有5趟。", "## 城市：上海总览（明细）\n共有8趟。"),
    ("- 上海（明细）\n共有2趟。", None),
    ("上海（明细）\n总计：2趟", None),
    ("1. _上海_（明细）\n   - 总览\n共有2趟。\n2. 总览\n共有5趟。",
     "1. _上海_（明细）\n   - 总览\n共有2趟。\n2. 总览\n共有8趟。"),
    ("- 城市：上海（明细）\n共有2趟。\n- 总览\n共有5趟。",
     "- 城市：上海（明细）\n共有2趟。\n- 总览\n共有8趟。"),
    ("- 核对对象：上海（明细）\n共有5趟。", "- 核对对象：上海（明细）\n共有8趟。"),
    ("- 上海总览（明细）\n共有5趟。", "- 上海总览（明细）\n共有8趟。"),
    ("## 上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有5趟。",
     "## 上海（明细）\n### 总览\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 上海总览（明细）\n共有5趟。", "## 上海总览（明细）\n共有8趟。"),
    ("## 上海（总览）\n共有5趟。", "## 上海（总览）\n共有8趟。"),
    ("## 城市：上海：明细\n共有2趟。", None),
    ("## 城市: **上海**：明细\n共有2趟。\n## 总览\n共有5趟。",
     "## 城市: **上海**：明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 城市：上海总览：明细\n共有5趟。", "## 城市：上海总览：明细\n共有8趟。"),
    ("## 1. **上海**: 明细\n共有2趟。\n## 总览\n共有5趟。", "## 1. **上海**: 明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 上海总览：明细\n共有5趟。", "## 上海总览：明细\n共有8趟。"),
    ("**上海**\n共有2趟。", None),
    ("**上海（共2趟）**\n共有2趟。", None),
    ("## 上海（共2趟，占25%）\n共有2趟。", None),
    ("## 城市：上海(共2趟, 占 25.0%)\n共有2趟。", None),
    ("按城市统计\n  **上海（共2趟）**\n    **明细**\n共有2趟。\n  **总览**\n共有5趟。",
     "按城市统计\n  **上海（共2趟）**\n    **明细**\n共有2趟。\n  **总览**\n共有8趟。"),
    ("**上海市（共2趟）**\n共有5趟。", "**上海市（共2趟）**\n共有8趟。"),
    ("**上海（共2趟记录）**\n共有5趟。", "**上海（共2趟记录）**\n共有8趟。"),
    ("- **上海**\n共有2趟。", None),
    ("- 上海\n  共有2趟。", None),
    ("+ 上海\n  共有2趟。", None),
    ("* 上海\n  共有2趟。", None),
    ("- _上海_\n  共有2趟。", None),
    ("- *上海*\n  共有2趟。", None),
    ("1. *上海*\n   - *总览*\n   共有2趟。\n2. *总览*\n   共有5趟。",
     "1. *上海*\n   - *总览*\n   共有2趟。\n2. *总览*\n   共有8趟。"),
    ("1. _上海_\n   - _总览_\n   共有2趟。\n2. _总览_\n   共有5趟。",
     "1. _上海_\n   - _总览_\n   共有2趟。\n2. _总览_\n   共有8趟。"),
    ("- 上海\n  - 总览\n  共有2趟。\n- 总览\n  共有5趟。",
     "- 上海\n  - 总览\n  共有2趟。\n- 总览\n  共有8趟。"),
    ("城市：上海\n总计：2趟。", None),
    ("上海\n共有2趟。", None),
    ("城市: _上海_：明细\n  总览\n共有2趟。\n总览\n共有5趟。",
     "城市: _上海_：明细\n  总览\n共有2趟。\n总览\n共有8趟。"),
    ("城市：上海\n已完成核对\n总计：2趟。\n总览\n总计：5趟。",
     "城市：上海\n已完成核对\n总计：2趟。\n总览\n总计：8趟。"),
    ("核对对象：上海\n总计：5趟。", "核对对象：上海\n总计：8趟。"),
    ("城市：上海已核对。\n总计：5趟。", "城市：上海已核对。\n总计：8趟。"),
    ("- 城市：上海\n总计：2趟。", None),
    ("- 城市：上海：明细\n共有2趟。", None),
    ("- 城市：上海：明细\n共有2趟。\n- 总览\n共有5趟。",
     "- 城市：上海：明细\n共有2趟。\n- 总览\n共有8趟。"),
    ("1. 城市: _上海_：明细\n  - 总览\n共有2趟。\n2. 总览\n共有5趟。",
     "1. 城市: _上海_：明细\n  - 总览\n共有2趟。\n2. 总览\n共有8趟。"),
    ("- 核对对象：上海：明细\n共有5趟。", "- 核对对象：上海：明细\n共有8趟。"),
    ("- 城市：上海：已核对。\n共有5趟。", "- 城市：上海：已核对。\n共有8趟。"),
    ("1. 城市: _上海_\n  - 总览\n总计：2趟。\n2. 总览\n总计：5趟。",
     "1. 城市: _上海_\n  - 总览\n总计：2趟。\n2. 总览\n总计：8趟。"),
    ("- 核对对象：上海\n总计：5趟。", "- 核对对象：上海\n总计：8趟。"),
    ("- 城市：上海已核对。\n总计：5趟。", "- 城市：上海已核对。\n总计：8趟。"),
    ("- 上海\n- 备注：已核对\n总计：2趟。", None),
    ("+ 上海：已核对。\n共有5趟。", "+ 上海：已核对。\n共有8趟。"),
    ("* **上海**\n* 已完成核对\n共有2趟。", None),
    ("- **上海**\n  - **明细**\n共有2趟。", None),
    ("- **上海**\n  - **明细**\n共有2趟。\n- **总览**\n共有5趟。",
     "- **上海**\n  - **明细**\n共有2趟。\n- **总览**\n共有8趟。"),
    ("+ 城市：\n  + 上海：\n\t* 明细：\n共有2趟。\n+ 总览：\n共有5趟。",
     "+ 城市：\n  + 上海：\n\t* 明细：\n共有2趟。\n+ 总览：\n共有8趟。"),
    ("1. **上海**\n   1. **明细**\n共有2趟。", None),
    ("- **上海**：\n共有2趟。", None),
    ("* **上海**\n共有2趟。\n* **总览**\n共有5趟。", "* **上海**\n共有2趟。\n* **总览**\n共有8趟。"),
    ("+ 上海：\n共有2趟。\n+ 总览：\n共有5趟。", "+ 上海：\n共有2趟。\n+ 总览：\n共有8趟。"),
    ("1. **上海**\n共有2趟。", None),
    ("1. 上海\n共有2趟。", None),
    ("（1）上海\n   1. 总览\n共有2趟。\n2、总览\n共有5趟。",
     "（1）上海\n   1. 总览\n共有2趟。\n2、总览\n共有8趟。"),
    ("1. 上海：已核对。\n共有5趟。", "1. 上海：已核对。\n共有8趟。"),
    ("上海：\n1. 已完成核对\n共有2趟。", None),
    ("（1）**上海**\n共有2趟。\n2、**总览**\n共有5趟。", "（1）**上海**\n共有2趟。\n2、**总览**\n共有8趟。"),
    ("上海：明细\n共有2趟。", None),
    ("上海：明细\n共有2趟。\n总览\n共有5趟。", "上海：明细\n共有2趟。\n总览\n共有8趟。"),
    ("1. _上海_: 明细\n共有2趟。\n2. 总览\n共有5趟。", "1. _上海_: 明细\n共有2趟。\n2. 总览\n共有8趟。"),
    ("核对对象：上海：明细\n共有5趟。", "核对对象：上海：明细\n共有8趟。"),
    ("上海：明细已核对。\n共有5趟。", "上海：明细已核对。\n共有8趟。"),
    ("上海：\n共有2趟。", None),
    ("**上海**\n共有2趟", None),
    ("**上海**\n**共有2趟**", None),
    ("**上海**\n**共有2趟**\n总计：2趟", None),
    ("**上海**\n__共有2趟__\n总计：2趟", None),
    ("**上海**\n__共有2趟，其中1趟未登记__\n总计：2趟", None),
    ("**上海**\n__共有2趟__\n__北京__\n总计：6趟", None),
    ("**上海**\n__共有2趟__\n__总览__\n总计：5趟",
     "**上海**\n__共有2趟__\n__总览__\n总计：8趟"),
    ("__共有2趟__\n总计：5趟", "__共有2趟__\n总计：8趟"),
    ("**上海**\n**共有2趟，其中1趟未登记**", None),
    ("**上海**\n**共有2趟, 其中1趟未登记。**\n**总览**\n**共有5趟**",
     "**上海**\n**共有2趟, 其中1趟未登记。**\n**总览**\n**共有8趟**"),
    ("**上海**\n**共有2趟；其中1趟未登记**", None),
    ("**上海**\n**共有2趟**\n**北京**\n**总计：6趟。**", None),
    ("**共有5趟**", "**共有8趟**"),
    ("**上海**\n**共有2趟**\n**总览**\n**共有5趟**",
     "**上海**\n**共有2趟**\n**总览**\n**共有8趟**"),
    ("**上海**\n**共有2趟**\n## 总览\n共有5趟。",
     "**上海**\n**共有2趟**\n## 总览\n共有8趟。"),
    ("- 上海（共2趟）\n总计：2趟", None),
    ("上海（共2趟）：\n总计：2趟", None),
    ("城市：上海（共2趟）:\n  明细：\n总计：2趟\n总览：\n总计：5趟",
     "城市：上海（共2趟）:\n  明细：\n总计：2趟\n总览：\n总计：8趟"),
    ("按城市统计\n  上海（共2趟）：\n  总计：2趟\n总览：\n总计：5趟",
     "按城市统计\n  上海（共2趟）：\n  总计：2趟\n总览：\n总计：8趟"),
    ("南京（共2趟）：\n总计：5趟", "南京（共2趟）：\n总计：8趟"),
    ("上海市（共2趟）:\n总计：5趟", "上海市（共2趟）:\n总计：8趟"),
    ("核对对象：上海（共2趟）：\n总计：5趟", "核对对象：上海（共2趟）：\n总计：8趟"),
    ("上海（共2趟）\n总计：5趟", "上海（共2趟）\n总计：8趟"),
    ("1. 上海（共 2 趟）\n总计：2趟", None),
    ("- 城市：上海（共 2趟）\n总计：2趟", None),
    ("1. 城市: 上海（共2 趟）\n   - 总览\n总计：2趟\n2. 总览\n总计：5趟",
     "1. 城市: 上海（共2 趟）\n   - 总览\n总计：2趟\n2. 总览\n总计：8趟"),
    ("- 南京（共2趟）\n总计：5趟", "- 南京（共2趟）\n总计：8趟"),
    ("1. 核对对象：上海（共2趟）\n总计：5趟", "1. 核对对象：上海（共2趟）\n总计：8趟"),
    ("## 上海（2趟）\n总计：2趟", None),
    ("## 上海( 2 趟)\n总计：2趟", None),
    ("## 上海（共 2 趟）\n总计：2趟", None),
    ("## 上海(2趟)\n### 明细\n总计：2趟\n## 总览\n总计：5趟",
     "## 上海(2趟)\n### 明细\n总计：2趟\n## 总览\n总计：8趟"),
    ("## 南京（2趟）\n总计：5趟", "## 南京（2趟）\n总计：8趟"),
    ("## 核对对象：上海（2趟）\n总计：5趟", "## 核对对象：上海（2趟）\n总计：8趟"),
    ("## 上海(2趟）\n总计：5趟", "## 上海(2趟）\n总计：8趟"),
    ("## 上海(共2趟)\n总计：2趟\n## 总览\n总计：5趟",
     "## 上海(共2趟)\n总计：2趟\n## 总览\n总计：8趟"),
    ("## 上海（共2趟）\n总计：2趟\n## 总览\n总计：5趟",
     "## 上海（共2趟）\n总计：2趟\n## 总览\n总计：8趟"),
    ("## 南京(共2趟)\n总计：5趟", "## 南京(共2趟)\n总计：8趟"),
    ("## 上海(共2趟）\n总计：5趟", "## 上海(共2趟）\n总计：8趟"),
    ("## 上海（共2趟）\n共有2趟。", None),
    ("## 上海（共 2 趟）\n共有2趟。", None),
    ("## 上海（共 2 趟）\n总计：2趟", None),
    ("## 上海（共 2趟）\n共有2趟。", None),
    ("## 上海（共2 趟）\n共有2趟。", None),
    ("## 1. 城市：上海（共 2 趟）\n### 明细\n共有2趟。\n## 总览\n共有5趟。",
     "## 1. 城市：上海（共 2 趟）\n### 明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 南京（共 2 趟）\n共有5趟", "## 南京（共 2 趟）\n共有8趟"),
    ("## 核对对象：上海（共 2 趟）\n共有5趟", "## 核对对象：上海（共 2 趟）\n共有8趟"),
    ("## 1. 上海（共2趟）\n共有2趟", None),
    ("## 1. 上海（共2趟）\n### 明细\n共有2趟。\n## 总览\n共有5趟。",
     "## 1. 上海（共2趟）\n### 明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 1. 上海市（共2趟）\n共有5趟", "## 1. 上海市（共2趟）\n共有8趟"),
    ("## 1. 核对对象：上海（共2趟）\n共有5趟", "## 1. 核对对象：上海（共2趟）\n共有8趟"),
    ("## 城市：上海（共2趟）\n共有2趟", None),
    ("## 城市：上海（共2趟）\n共有2趟\n## 总览\n共有5趟",
     "## 城市：上海（共2趟）\n共有2趟\n## 总览\n共有8趟"),
    ("## 1. 城市: **上海**（共2趟）\n共有2趟", None),
    ("## **上海**（共2趟）\n共有2趟。", None),
    ("## **上海**(共2趟)\n### 明细\n共有2趟。\n## 总览\n共有5趟。",
     "## **上海**(共2趟)\n### 明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 核对对象：上海（共2趟）\n共有5趟", "## 核对对象：上海（共2趟）\n共有8趟"),
    ("## 城市：上海市（共2趟）\n共有5趟", "## 城市：上海市（共2趟）\n共有8趟"),
    ("## 上海（共2趟）\n### 明细\n共有2趟。\n## 总览\n共有5趟。",
     "## 上海（共2趟）\n### 明细\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 上海\n共有2趟。\n## 总览\n共有5趟。", "## 上海\n共有2趟。\n## 总览\n共有8趟。"),
    ("## 总览\n共有5趟。", "## 总览\n共有8趟。"),
])
@pytest.mark.parametrize("limit", [2, 1])
def test_group_heading_scopes_count_until_peer_section(body, expected, limit):
    frame = pd.DataFrame({"城市": ["上海"] * 2 + ["北京"] * 6})
    plan = validate_plan({
        "group_by": ["城市"], "metrics": [{"name": "趟", "func": "count"}],
        "sort_by": "趟", "descending": True, "limit": limit,
    }, frame)
    result = execute_plan(frame, plan, question="按城市统计，一共多少趟？")
    assert [row[0] for row in result.rows] == ["北京", "上海"][:limit]
    assert set(result.all_group_labels) == {"北京", "上海"}
    checked, appended = reconcile_answer_with_totals(body, result)
    assert appended and checked.startswith(body + "\n\n") and "全表 趟 = 8。" in checked
    checked, _ = strip_code_separators(checked, result)
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if expected is None else (expected, True))


@pytest.mark.parametrize("body, expected", [
    ("**上海**\n共有2条记录", None),
    ("**上海（共2条记录）**\n共有2条记录", None),
    ("**上海**\n**共有2条**", None),
    ("**上海**\n**共有2条记录**", None),
    ("**上海**\n**共有2条记录，其中1条未登记**", None),
    ("**共有5条记录**", "**共有8条记录**"),
    ("## 上海市（共2条记录）\n共有5条记录", "## 上海市（共2条记录）\n共有8条记录"),
    ("## 核对对象：上海（共2条记录）\n共有5条记录", "## 核对对象：上海（共2条记录）\n共有8条记录"),
    ("## 1. 城市：上海（共2条记录）\n### 明细\n共有2条记录\n## 总览\n共有5条记录",
     "## 1. 城市：上海（共2条记录）\n### 明细\n共有2条记录\n## 总览\n共有8条记录"),
    ("**上海**\n**共有2条记录**\n**总览**\n**共有5条记录**",
     "**上海**\n**共有2条记录**\n**总览**\n**共有8条记录**"),
    ("**上海**\n**共有2条记录**\n## 总览\n共有5条记录。",
     "**上海**\n**共有2条记录**\n## 总览\n共有8条记录。"),
])
def test_record_count_scope(body, expected):
    frame = pd.DataFrame({"城市": ["上海"] * 2 + ["北京"] * 6})
    plan = validate_plan({"group_by": ["城市"], "metrics": [{"name": "条记录", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按城市统计，一共多少条记录？")
    assert dict(result.rows) == {"上海": 2, "北京": 6}
    checked, appended = reconcile_answer_with_totals(body, result)
    assert appended and checked.startswith(body + "\n\n") and "全表 条记录 = 8。" in checked
    checked, _ = strip_code_separators(checked, result)
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if expected is None else (expected, True))
    if expected is None:
        heading, statement = body.splitlines()
        labels = set(result.all_group_labels)
        level = _count_group_level(heading, labels, None)
        assert level == _count_group_level(statement, labels, level) == 7


def test_markdown_record_count_preserves_group_and_table_note():
    frame = pd.DataFrame({"城市": ["上海"] * 2 + ["北京"] * 6})
    plan = validate_plan({"group_by": ["城市"], "metrics": [{"name": "条记录", "func": "count"}]}, frame)
    result = execute_plan(frame, plan, question="按城市统计，一共多少条记录？")
    heading = "## 上海（共2条记录）"
    body = heading + "\n共有2条记录"
    checked, appended = reconcile_answer_with_totals(body, result)
    checked, _ = strip_code_separators(checked, result)
    assert appended and checked.startswith(body + "\n\n") and "全表 条记录 = 8。" in checked
    assert reconcile_free_answer(checked, frame, "zh-CN", result=result) == (checked, False)
    assert _count_group_level(heading, set(result.all_group_labels), None) == 2


def test_bold_counted_group_depth():
    labels = {"上海"}
    assert _count_group_level("**上海（共2趟）**", labels, None) == 7
    assert _count_group_level("  __上海（共2条记录）__", labels, None) == 9
    assert _count_group_level("  **上海（共2趟）**", labels, 2) == 2
    assert _count_group_level("上海（共2趟）：", labels, None) == 7
    assert _count_group_level("  上海（共2趟）:", labels, None) == 9
    assert _count_group_level("上海（共2趟）", labels, None) is None


def test_bold_count_preserves_scope_unless_it_is_a_known_heading():
    assert _count_group_level("__共有2趟__", {"上海"}, 9) == 9
    assert _count_group_level("__共有2趟__", {"上海", "共有2趟"}, 9) == 7
    assert _count_group_level("**共有2条记录**", {"上海", "共有2条记录"}, 9) == 7
    assert _count_group_level("**共有2条记录明细**", {"上海"}, 9) is None
    assert _count_group_level("**共有2趟记录**", {"上海"}, 9) is None
    assert _count_group_level("**共有2趟**", {"上海"}, 9) == 9
    assert _count_group_level("**共有2趟**", {"上海", "共有2趟"}, 9) == 7
    assert _count_group_level("**共有2趟明细**", {"上海"}, 9) is None


def test_single_star_group_requires_list_and_exact_label():
    assert _count_group_level("- *上海*", {"上海"}, None) == 7
    assert _count_group_level("  1. *上海*", {"上海"}, None) == 9
    assert _count_group_level("- *上海*", {"*上海*"}, None) == 7
    assert _count_group_level("- *总览*", {"上海"}, 7) is None
    for line in ("*上海*", "- *未知*", "- *上海*的统计", "- *上海", "- 上海*",
                 "- **上海*", "- *上海**", "- * 上海*", "- *上海 *"):
        assert _count_group_level(line, {"上海"}, None) is None
        assert _count_group_level(line, {"上海"}, 9) == 9


def test_underscore_group_requires_paired_markers_and_exact_label():
    for title in ("__上海", "上海__", "__上海_", "__上海总览__", "__上_海__",
                  "_上海", "上海_", "_上海__", "_ 上海_", "_上海 _", "_上海总览_", "_上_海_"):
        assert _count_group_level("## " + title, {"上海"}, None) is None
    assert _count_group_level("## _上海_", {"上海"}, None) == 2
    assert _count_group_level("## 上_海", {"上_海"}, None) == 2
    assert _count_group_level("## _上_海_", {"上_海"}, None) == 2
    assert _count_group_level("## __上_海__", {"上_海"}, None) == 2
    assert _count_group_level("## _上海_", {"_上海_"}, None) == 2
    assert _count_group_level("- _上海_", {"上海"}, None) == 7
    assert _count_group_level("- _上海_", {"_上海_"}, None) == 7
    assert _count_group_level("- _上海总览_", {"上海"}, None) is None
    assert _count_group_level("- _总览_", {"上海"}, 7) is None


def test_numbered_bold_heading_preserves_decimal_labels():
    assert _count_group_level("1. **上海**", {"上海"}, None) == 7
    assert _count_group_level("1. **1.5**", {"1.5"}, None) == 7
    assert _count_group_level("**1.5**", {"5"}, None) is None
    assert _count_group_level("1.5 **上海**", {"上海"}, None) is None


def test_grouped_count_keeps_other_requested_total_and_chart_note():
    frame = pd.DataFrame({"车间": ["甲", "甲", "乙"], "重量": [1, 2, 3]})
    plan = validate_plan({"group_by": ["车间"], "metrics": [
        {"name": "趟", "func": "count"}, {"name": "重量", "func": "sum", "col": "重量"},
    ]}, frame)
    result = execute_plan(frame, plan, question="各车间一共多少趟，重量合计多少？")
    checked, appended = reconcile_answer_with_totals("共有5趟。", result)
    assert appended and "全表 趟 = 3。" in checked and "全表 重量 = 6。" in checked
    assert reconcile_free_answer(checked, frame, "zh-CN", result=result, missing_chart=True) == (
        "共有3趟。\n\n**更正（程序核对）**\n全表 重量 = 6。\n\n源表缺少可绘制所问指标的数据，本次未出图。", True,
    )


@pytest.mark.parametrize("heading,subtotal", [
    ("城市：上海 / 状态：未登记", True),
    ("状态:未登记 / 城市:上海", True),
    ("核对对象：上海 / 状态：未登记", False),
    ("城市：上海 / 城市：北京", False),
    ("城市：上海 / 状态：已登记", False),
    ("城市：A/B / 状态：未登记", True),
    ("城市：A/B / 状态：已登记", False),
    ("城市：A／B／状态：未登记", True),
])
def test_multiple_group_dimensions(heading, subtotal):
    city = "A/B" if "A/B" in heading else "A／B" if "A／B" in heading else "上海"
    frame = pd.DataFrame({"城市": [city, city, "北京"], "状态": ["未登记", "未登记", "已登记"]})
    plan = validate_plan({
        "group_by": ["城市", "状态"], "metrics": [{"name": "趟", "func": "count"}],
        "sort_by": "趟", "descending": True, "limit": 2,
    }, frame)
    result = execute_plan(frame, plan, question="按城市和状态统计，一共多少趟？")
    body = f"## {heading}\n共有2趟。"
    checked, _ = reconcile_answer_with_totals(body, result)
    checked, _ = strip_code_separators(checked, result)
    actual = reconcile_free_answer(checked, frame, "zh-CN", result=result)
    assert actual == ((checked, False) if subtotal else (body.replace("2趟", "3趟"), True))
