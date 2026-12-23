"""ASK-PY2-1130: upload-table share questions that were refused or computed over the whole table.

Two roots are pinned here.

1. The fixed rollup refused a share question only because of how the answer should be drawn
   ("..., 用饼图显示") or because the total was spelled out ("占总产量的百分比"). Fixing that with more
   share grammar is a sentence rule (gate), so since 12-01 these keep main's honest refusal with no number
   until a structural fix lands; an unresolved condition after them is still refused by name.
2. A planner that cannot bind a restriction ("只统计夜班") used to have no way to say so, and the
   server then computed over every row. The plan now carries unresolved_condition and the server
   refuses by name before it executes anything.
"""
import json

import pandas as pd
import pytest

from smartbi.services import upload_daily_ask
from smartbi.services.row_level_qa import build_plan_prompt, answer_row_level
from smartbi.services.upload_daily_ask import _prepare_upload_rollup, upload_rollup_intent

FRAME = pd.DataFrame([
    {"日期": "2026-10-01", "产品": "A", "产量": 10.5},
    {"日期": "2026-10-02", "产品": "B", "产量": 20.25},
    {"日期": "2026-10-02", "产品": "A", "产量": 5.0},
])
META = [
    {"original_name": "日期", "is_dimension": True},
    {"original_name": "产品", "is_dimension": True},
    {"original_name": "产量", "is_measure": True},
]
SHARE_A = {
    "kind": "share",
    "numerator": {"col": "产量", "filters": [{"col": "产品", "op": "==", "value": "A"}]},
    "denominator": {"col": "产量"},
}
COMPOUND = "各产品订单条数占产量的占比"
NIGHT = "，只统计夜班。"


@pytest.mark.parametrize("locale,question", [
    ("zh-CN", "各产品产量占比，用饼图显示"),
    ("zh-CN", "各产品产量占比，以饼图展示。"),
    ("zh-CN", "各产品的产量占总产量的百分比"),
    ("en-US", "Show the percentage share of production by product, and show it as a pie chart"),
])
def test_share_with_presentation_or_spelled_out_total_is_refused_without_a_number(locale, question):
    # 降本40 12-01 15:47: the sentence-shape grammar that computed these (3e0f177c40) broke the no-sentence-rules
    # gate, and handing them to the planner (8c72ad8181) could not be evaluated against the real model. Until the
    # structural refusal card (unapplied plan filter => no share) lands, they keep main's behaviour: an honest
    # refusal and never a number.
    assert upload_rollup_intent(question) == "share"
    prepared = _prepare_upload_rollup(question, FRAME, META, locale)
    assert getattr(prepared, "func", None) is upload_daily_ask.upload_rollup_refusal
    text = prepared().text
    assert text and "43.36" not in text and "56.64" not in text and "15.5" not in text, text


def test_pie_tail_does_not_hide_an_unresolved_condition():
    question = "各产品产量占比，用饼图显示，只统计夜班。"
    prepared = _prepare_upload_rollup(question, FRAME, META, "zh-CN")
    assert getattr(prepared, "func", None) is upload_daily_ask.upload_rollup_refusal
    assert "夜班" in prepared().text


def _planner(plan, calls):
    async def call(prompt, system):
        calls.append(prompt)
        return json.dumps(plan, ensure_ascii=False)
    return call


async def _ask(question, plan):
    calls = []
    outcome = await answer_row_level(question, FRAME, list(FRAME.columns), _planner(plan, calls), META,
                                     bind_answer=True)
    return outcome, calls


async def test_compound_share_reaches_the_planner_and_unparseable_condition_is_refused_by_name():
    question = COMPOUND + NIGHT
    assert upload_rollup_intent(question) == "share"
    # 降本40 12-01: the upload entry keeps main's refusal for compound shares (no planner hand-off yet).
    _assert_rollup_refuses_without_a_number(question)
    # The planner's own guard still refuses an unresolved condition by name on any path that reaches it.
    plan = {"intent": "compute", "publish": "exact", "operation": SHARE_A, "unresolved_condition": "夜班"}
    outcome, calls = await _ask(question, plan)
    assert len(calls) == 1, "a retry could let the planner drop the condition"
    assert outcome.kind == "refuse" and "夜班" in outcome.text
    assert outcome.result is None and not outcome.facts and not outcome.answer


def _assert_rollup_refuses_without_a_number(question):
    prepared = _prepare_upload_rollup(question, FRAME, META, "zh-CN")
    assert getattr(prepared, "func", None) is upload_daily_ask.upload_rollup_refusal
    text = prepared().text
    assert text and not any(number in text for number in ("43.36", "56.64", "15.5", "20.25")), text


async def test_same_compound_share_without_the_condition_is_computed():
    _assert_rollup_refuses_without_a_number(COMPOUND)  # upload entry: main's refusal
    plan = {"intent": "compute", "publish": "exact", "operation": SHARE_A}
    outcome, _ = await _ask(COMPOUND, plan)
    assert outcome.kind == "computed" and outcome.facts
    assert "43.36" in outcome.text


@pytest.mark.parametrize("blank", ["", "  ", None])
async def test_an_empty_unresolved_condition_does_not_block_a_computable_plan(blank):
    plan = {"intent": "compute", "publish": "exact", "operation": SHARE_A, "unresolved_condition": blank}
    outcome, _ = await _ask(COMPOUND, plan)
    assert outcome.kind == "computed"


@pytest.mark.parametrize("marker, shown", [
    (["夜班"], "夜班"),
    (["夜班", "B线"], "夜班、B线"),
    ({"班次": "夜班"}, "夜班"),
    ({"shift": {"nested": 1}}, "问题里的限定条件"),
    (True, "问题里的限定条件"),
    (1, "问题里的限定条件"),
    ([{"col": "班次", "value": "夜班"}], "班次、夜班"),
    ([True, {"x": None}], "问题里的限定条件"),
    ([["夜班"], "夜班"], "夜班"),
])
async def test_any_non_empty_unresolved_condition_marker_refuses_whatever_its_json_type(marker, shown):
    # Review F2 (11-30): only str markers used to refuse; list / dict / true computed over every row.
    plan = {"intent": "compute", "publish": "exact", "operation": SHARE_A, "unresolved_condition": marker}
    outcome, calls = await _ask(COMPOUND + NIGHT, plan)
    assert len(calls) == 1
    assert outcome.kind == "refuse" and shown in outcome.text
    # Review F2-delta (11-30): never show a Python repr to the customer.
    for leak in ("{", "}", "[", "]", "'", "True", "None"):
        assert leak not in outcome.text, f"raw repr fragment {leak!r} leaked: {outcome.text}"
    assert outcome.result is None and not outcome.facts and not outcome.answer


@pytest.mark.parametrize("blank", [[], {}, False, ["", "  "], (), [None, False, [], ""]])
async def test_empty_non_string_markers_still_compute(blank):
    plan = {"intent": "compute", "publish": "exact", "operation": SHARE_A, "unresolved_condition": blank}
    outcome, _ = await _ask(COMPOUND, plan)
    assert outcome.kind == "computed" and "43.36" in outcome.text


def test_the_planner_prompt_offers_the_unresolved_condition_way_out():
    prompt = build_plan_prompt(COMPOUND + NIGHT, FRAME)
    daily = build_plan_prompt(COMPOUND + NIGHT, FRAME, daily=True)
    assert "unresolved_condition" in prompt and "unresolved_condition" in daily


GROUP_SHARE = {
    "intent": "compute", "publish": "exact", "group_by": ["产品"],
    "metrics": [{"func": "sum", "col": "产量", "name": "总产量"}],
    "include_group_share": True,
}
DAY_FILTER = {"col": "日期", "op": ">=", "value": "2026-10-02"}
WRONG_DAY = {**DAY_FILTER, "value": "2026-10-01"}
REVERSED_DAY = {**DAY_FILTER, "op": "<="}


@pytest.mark.parametrize("plan", [
    {**GROUP_SHARE, "filters": [REVERSED_DAY]},
    {"operation": {**SHARE_A, "window": {"col": "日期", "end": "2026-10-02"}}},
    {"operation": {**SHARE_A,
                   "numerator": {**SHARE_A["numerator"], "filters": [*SHARE_A["numerator"]["filters"], DAY_FILTER]},
                   "denominator": {**SHARE_A["denominator"], "filters": [REVERSED_DAY]}}},
    {**GROUP_SHARE, "filters": [WRONG_DAY]},
    {"operation": {**SHARE_A, "filters": [WRONG_DAY]}},
    {"operation": {**SHARE_A, "window": {"col": "日期", "start": "2026-10-01"}}},
    {"operation": {**SHARE_A,
                   "numerator": {**SHARE_A["numerator"], "filters": [*SHARE_A["numerator"]["filters"], DAY_FILTER]},
                   "denominator": {**SHARE_A["denominator"], "filters": [WRONG_DAY]}}},
])
async def test_share_refuses_wrong_day(plan):
    outcome, calls = await _ask("10月2日以后各产品产量分别占多少", {
        "intent": "compute", "publish": "exact", **plan,
    })
    assert outcome.kind == "refuse", outcome.text
    assert len(calls) == 1 and "10月2日" in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


END_FILTER = {**REVERSED_DAY, "value": "2026-10-03"}


@pytest.mark.parametrize("bounds,missing", [
    ([], "2026-10-02"),
    ([END_FILTER], "2026-10-02"),
    ([DAY_FILTER], "2026-10-03"),
    ([DAY_FILTER, {**END_FILTER, "col": "交货日期"}], "2026-10-03"),
    ([DAY_FILTER, END_FILTER], None),
])
async def test_share_compact_iso_range(bounds, missing):
    frame = FRAME.assign(交货日期=FRAME["日期"].iloc[::-1].tolist())
    meta = [{**META[0], "is_time": True}, *META[1:], {"original_name": "交货日期", "is_time": True}]
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": bounds}}
    outcome = await answer_row_level("2026-10-02-2026-10-03产品A产量占总产量多少", frame,
                                     list(frame.columns), _planner(plan, []), meta, bind_answer=True)
    if missing:
        assert outcome.kind == "refuse" and missing in outcome.text
        assert outcome.result is None and not outcome.answer and not outcome.facts
    else:
        assert outcome.kind == "computed" and "19.80" in outcome.text


@pytest.mark.parametrize("interval", [
    "10月2日-2026-10-03", "2026-10-02-10月3号", "10月2日 -2026-10-03",
    "2026-10-02- 10月3日", "2 ottobre-2026-10-03", "2026-10-02-October 3",
])
@pytest.mark.parametrize("bounds,expected", [
    ([DAY_FILTER], "refuse"), ([END_FILTER], "refuse"), ([DAY_FILTER, END_FILTER], "computed"),
    ([{**DAY_FILTER, "op": "=="}], "refuse"), ([{**END_FILTER, "op": "=="}], "refuse"),
])
async def test_share_mixed_range_requires_both_days(interval, bounds, expected):
    frame = FRAME.copy()
    frame.loc[0, "日期"] = "2026-10-03"
    meta = [{**META[0], "is_time": True}, *META[1:]]
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": bounds}}
    outcome = await answer_row_level(f"{interval} 产品A产量占总产量多少", frame,
                                     list(frame.columns), _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == expected, outcome.text
    if expected == "computed":
        assert "43.36%" in outcome.text
    else:
        assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("first_day,op", [
    ("2026-10-1", ">="), ("2026-9-30", ">"), ("2026-10-1", "<"), ("2026-9-30", "<="),
])
async def test_share_refuses_unsafe_calendar_order(first_day, op):
    frame = FRAME.copy()
    frame.loc[0, "日期"] = first_day
    meta = [{**META[0], "is_time": True}, *META[1:]]
    plan = {"intent": "compute", "publish": "exact",
            "operation": {**SHARE_A, "filters": [{**DAY_FILTER, "op": op}]}}
    outcome = await answer_row_level(f"日期{op}2026-10-02 的产品A产量占总产量多少", frame,
                                     list(frame.columns), _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == "refuse", outcome.text
    assert "2026-10-02" in outcome.text and "43.36" not in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("symbol,op,accepted", [
    ("≥", ">=", True), ("≥", "==", False), ("≥", ">", False),
    (" >= ", ">=", True), ("≤", "<=", True), ("<=", "<", False),
    ("<", "<", True), ("<", "<=", False), (">", ">=", False),
    ("!=", "==", False), (" != ", "!=", True),
])
async def test_group_share_date_comparison_prefix(symbol, op, accepted):
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "op": op}]}
    outcome, calls = await _ask(f"日期{symbol}2026-10-02 的各产品产量占比", plan)
    assert len(calls) == 1
    if accepted:
        assert outcome.kind == "computed", outcome.text
    else:
        assert outcome.kind == "refuse" and "2026-10-02" in outcome.text
        assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("col,role", [
    ("日期编码", {"is_dimension": True}),
    ("SKU日期", {"is_dimension": True}),
    ("编码时间", {"is_dimension": True}),
    ("SKU时间", {"is_dimension": True}),
    ("累计时间", {"is_dimension": True, "is_measure": True}),
    ("入库日", {"is_dimension": True, "is_measure": True}),
    ("订单日", {"is_measure": True}),
    ("签收日", {"is_measure": True}),
    ("签收日编码", {"is_dimension": True}),
    ("订单编号", {"is_dimension": True}),
    ("客户", {"is_dimension": True}),
    ("节假日", {"is_dimension": True}),
    ("产品", {"is_dimension": True}),
    ("日期", {"is_measure": True}),
])
def test_excluded_day_preserves_non_date_values(col, role):
    from smartbi.services.row_level_qa import _apply_filter

    frame = pd.DataFrame({col: ["2026-10-02", "2026-10-02 09:00:00", None]})
    f = {**DAY_FILTER, "col": col, "op": "!="}
    mask = _apply_filter(frame, f, role=role, bound_day_filters={(col, "!=", f["value"])})
    assert mask.tolist() == [False, True, True]
    assert _apply_filter(frame, {**f, "op": "=="}, role=role, bound_day_filters={
        (col, "==", f["value"])}).tolist() == [True, False, False]
    boundary = {**f, "op": "<="}
    assert _apply_filter(frame, boundary, role=role, bound_day_filters={
        (col, "<=", f["value"])}).tolist() == [True, False, False]


@pytest.mark.parametrize("other,boundary,expected", [
    ("2026-10-02 15:00:00", "2026-10-02", [False, False, True]),
    ("2026-10-02 15:00:00", "2026-10-02 09:00:00", [False, True, True]),
    ("2026-02-30", "2026-10-02", [True, True, True]),
    ("非日期", "2026-10-02", [True, True, True]),
])
@pytest.mark.parametrize("col", ["日期", "入库时间", "入库日", "订单日", "签收日", "生产日"])
def test_dimension_day_requires_valid_bound_iso(other, boundary, expected, col):
    from smartbi.services.row_level_qa import ValueNotFound, _apply_filter

    frame = pd.DataFrame({col: ["2026-10-02 09:00:00", other, None]})
    f = {**DAY_FILTER, "col": col, "op": "!=", "value": boundary}
    days = {(col, "!=", "2026-10-02")}
    assert _apply_filter(frame, f, role=META[0], bound_day_filters=days).tolist() == expected
    equality = {**f, "op": "=="}
    bindings = {(col, "==", "2026-10-02")}
    if all(expected):
        with pytest.raises(ValueNotFound):
            _apply_filter(frame, equality, role=META[0], bound_day_filters=bindings)
    assert _apply_filter(frame, equality, role=META[0], strict_values=False,
                         bound_day_filters=bindings).tolist() == [not excluded for excluded in expected]
    if boundary == "2026-10-02":
        assert _apply_filter(frame, f, role=META[0]).tolist() == [True, True, True]


@pytest.mark.parametrize("col", ["日期", "入库时间", "入库日"])
def test_dimension_equality_requires_exact_binding(col):
    from smartbi.services.row_level_qa import _apply_filter

    day = DAY_FILTER["value"]
    frame = pd.DataFrame({col: [day, day + " 15:00:00"]})
    f = {**DAY_FILTER, "col": col, "op": "=="}
    for bindings in (set(), {("交货日期", "==", day)}, {(col, "!=", day)}, {(col, "==", "2026-10-01")}):
        assert _apply_filter(frame, f, role=META[0], bound_day_filters=bindings).tolist() == [True, False]


@pytest.mark.parametrize("first_match", ["2026-10-02", "2026-10-02 09:00:00"])
async def test_share_dimension_equality_matches_closed_day(monkeypatch, first_match):
    from smartbi.services import row_level_qa as qa

    frame = FRAME.assign(日期=["2026-10-01", first_match, "2026-10-02 15:00:00"], 产量=[10, 20, 5])
    masks = []
    apply_filter = qa._apply_filter

    def capture(df, f, *args, **kwargs):
        mask = apply_filter(df, f, *args, **kwargs)
        if f["op"] == "==":
            masks.append(mask.tolist())
        return mask

    monkeypatch.setattr(qa, "_apply_filter", capture)

    async def run(filters, bind=True):
        calls = []
        outcome = await answer_row_level(
            "日期2026-10-02 的各产品产量占比", frame, list(frame.columns),
            _planner({**GROUP_SHARE, "filters": filters}, calls), META, bind_answer=bind)
        assert outcome.kind == "computed" and len(calls) == 1, outcome.text
        return outcome

    control = await run([DAY_FILTER, REVERSED_DAY])
    equality = [{**DAY_FILTER, "op": "=="}]
    actual = await run(equality)
    assert masks == [[False, True, True]]
    assert "命中 2 / 3 行" in actual.text
    assert "| B | 20 |" in actual.text and "| A | 5 |" in actual.text
    assert actual.result.columns == control.result.columns
    assert actual.result.rows == control.result.rows
    facts = [f for items in actual.result.supplemental_facts.values() for f in items]
    assert sorted((float(f.numerator.value), float(f.denominator.value)) for f in facts) == [(5, 25), (20, 25)]
    if first_match == DAY_FILTER["value"]:
        await run(equality, bind=False)
        assert masks[-1] == [False, True, False]


def test_dimension_range_requires_exact_binding():
    from smartbi.services.row_level_qa import _apply_filter

    frame = pd.DataFrame({"日期": ["2026-10-02 09:00:00", None]})
    for bindings in (set(), {("日期", ">", "2026-10-02")}, {("日期", "<=", "2026-10-01")},
                     {("交货日期", "<=", "2026-10-02")}):
        assert _apply_filter(frame, REVERSED_DAY, role=META[0], bound_day_filters=bindings).tolist() == [False, False]
    for other, value in [("2026-02-30", "2026-10-02"), ("2026-10-03", "2026-10-02 08:00:00")]:
        df = frame.fillna(other)
        mask = _apply_filter(df, {**REVERSED_DAY, "value": value}, role=META[0],
                             bound_day_filters={("日期", "<=", value)})
        assert not mask.iloc[0]


@pytest.mark.parametrize("period,start,matched", [
    ("2026-10-01至2026-10-02", "2026-10-01", 3),
    ("2026-10-02", "2026-10-02", 2),
])
async def test_share_dimension_inclusive_end(period, start, matched):
    frame = FRAME.assign(日期=["2026-10-01 08:00:00", "2026-10-02 09:00:00", "2026-10-02 15:00:00"])
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "value": start}, REVERSED_DAY]}
    outcome = await answer_row_level(f"日期{period} 的各产品产量占比", frame, list(frame.columns),
                                     _planner(plan, []), META, bind_answer=True)
    assert outcome.kind == "computed" and f"命中 {matched} / 3 行" in outcome.text, outcome.text


@pytest.mark.parametrize("group", [False, True])
@pytest.mark.parametrize("op,day,expected", [
    ("<", "2026-10-02", [True, False, False]),
    ("<=", "2026-10-02", [True, True, True]),
    (">", "2026-10-01", [False, True, True]),
    (">=", "2026-10-02", [False, True, True]),
])
async def test_share_dimension_day_range(monkeypatch, group, op, day, expected):
    from smartbi.services import row_level_qa as qa

    frame = FRAME.assign(日期=["2026-10-01 08:00:00", "2026-10-02 09:00:00", "2026-10-02 15:00:00"])
    boundary = {**DAY_FILTER, "op": op, "value": day}
    masks = []
    apply_filter = qa._apply_filter

    def capture(df, f, *args, **kwargs):
        mask = apply_filter(df, f, *args, **kwargs)
        if f["col"] == "日期":
            masks.append(mask.tolist())
        return mask

    monkeypatch.setattr(qa, "_apply_filter", capture)
    if group:
        plan = {**GROUP_SHARE, "filters": [boundary]}
        question = f"日期{op}{day} 的各产品产量占比"
    else:
        operation = dict(SHARE_A)
        for name in ("numerator", "denominator"):
            scope = SHARE_A[name]
            operation[name] = {**scope, "filters": [*scope.get("filters", []), boundary]}
        plan = {"intent": "compute", "publish": "exact", "operation": operation}
        question = f"日期{op}{day} 的产品A产量占总产量多少"
    outcome = await answer_row_level(question, frame, list(frame.columns), _planner(plan, []), META,
                                     bind_answer=True)
    assert outcome.kind == "computed", outcome.text
    assert masks == [expected] * (1 if group else 2), outcome.text
    rows = frame.loc[expected]
    total = rows["产量"].sum()
    amounts = rows.groupby("产品")["产量"].sum()
    facts = ([f for items in outcome.result.supplemental_facts.values() for f in items]
             if group else outcome.result.facts)
    assert sorted((float(f.numerator.value), float(f.denominator.value)) for f in facts) == sorted(
        (n, total) for n in (amounts if group else [amounts["A"]]))
    if not group:
        assert f"{amounts['A'] / total:.2%}" in outcome.text


@pytest.mark.parametrize("col,op,expected,amounts", [
    ("出库时间", "!=", [True, False, False], [10]),
    ("入库日", "!=", [True, False, False], [10]),
    ("入库日", "==", [False, True, True], [5, 20]),
    ("入库日", "<=", [True, True, True], [15, 20]),
    ("入库日", ">", [False, False, False], []),
    ("出库日", "!=", [True, False, False], [10]),
    ("出库日", "==", [False, True, True], [5, 20]),
    ("出库日", "<=", [True, True, True], [15, 20]),
    ("出库日", ">", [False, False, False], []),
    ("发货日", "!=", [True, False, False], [10]),
    ("发货日", "==", [False, True, True], [5, 20]),
    ("发货日", "<=", [True, True, True], [15, 20]),
    ("发货日", ">", [False, False, False], []),
    ("交货日", "!=", [True, False, False], [10]),
    ("交货日", "==", [False, True, True], [5, 20]),
    ("交货日", "<=", [True, True, True], [15, 20]),
    ("交货日", ">", [False, False, False], []),
    ("入库时间", "==", [False, True, True], [5, 20]),
    ("发货时间", "<=", [True, True, True], [15, 20]),
    ("发货时间", ">", [False, False, False], []),
])
@pytest.mark.parametrize("with_meta", [True, False])
async def test_share_bound_time_dimension(monkeypatch, col, op, expected, amounts, with_meta):
    day = DAY_FILTER["value"]
    morning = day + " 09:00:00" if col in ("入库日", "出库日", "发货日", "交货日") else day
    meta = [{**META[0], "original_name": col}, *META[1:]] if with_meta else None
    await _assert_bound_share(monkeypatch, col, op, expected, amounts, morning, meta)


@pytest.mark.parametrize("role", [None, "is_dimension", "is_time"])
@pytest.mark.parametrize("op,expected,amounts", [
    ("!=", [True, False, False], [10]),
    ("==", [False, True, True], [5, 20]),
    ("<=", [True, True, True], [15, 20]),
    (">", [False, False, False], []),
])
async def test_share_bound_order_day(monkeypatch, role, op, expected, amounts):
    meta = [{"original_name": "订单日", role: True}, *META[1:]] if role else None
    await _assert_bound_share(monkeypatch, "订单日", op, expected, amounts, DAY_FILTER["value"], meta)


@pytest.mark.parametrize("role", [
    None, {}, {"is_dimension": False, "is_measure": False}, {"is_dimension": True}, {"is_time": True},
], ids=["absent", "name-only", "roles-false", "dimension", "time"])
@pytest.mark.parametrize("op,product,amount", [
    ("!=", "B", 20), ("==", "A", 10), ("<=", "A", 10), (">", "B", 20),
])
async def test_share_bound_receipt_day(role, op, product, amount):
    meta = None if role is None else [{"original_name": "签收日", **role}, *META[1:]]
    frame = pd.DataFrame({"签收日": ["2026-10-02 09:00:00", "2026-10-03 15:00:00"],
                          "产品": ["A", "B"], "产量": [10, 20]})
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "col": "签收日", "op": op}]}
    outcome = await answer_row_level(f"签收日{op}2026-10-02 的各产品产量占比", frame, list(frame.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == "computed" and "命中 1 / 2 行" in outcome.text, outcome.text
    assert f"| {product} | {amount} |" in outcome.text
    fact, = [f for items in outcome.result.supplemental_facts.values() for f in items]
    assert float(fact.numerator.value) == float(fact.denominator.value) == amount


@pytest.mark.parametrize("col", ["日期", "订单日", "签收日", "生产日", "到货日", "验收日", "结算日"])
@pytest.mark.parametrize("role", [None, {}, {"is_dimension": True}], ids=["absent", "name-only", "dimension"])
async def test_share_bound_iso_day_excludes_timestamps(monkeypatch, col, role):
    meta = None if role is None else [{"original_name": col, **role}, *META[1:]]
    await _assert_bound_share(monkeypatch, col, "!=", [True, False, False], [10],
                              "2026-10-02 09:00:00", meta)


async def _assert_bound_share(monkeypatch, col, op, expected, amounts, morning, meta):
    from smartbi.services import row_level_qa as qa

    day = DAY_FILTER["value"]
    frame = pd.DataFrame({col: ["2026-10-01", morning, day + " 15:00:00"],
                          "产品": ["A", "B", "A"], "产量": [10, 20, 5]})
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "col": col, "op": op}]}
    masks = []
    apply_filter = qa._apply_filter

    def capture(df, f, *args, **kwargs):
        mask = apply_filter(df, f, *args, **kwargs)
        if f["col"] == col:
            masks.append(mask.tolist())
        return mask

    monkeypatch.setattr(qa, "_apply_filter", capture)
    outcome = await answer_row_level(f"{col}{op}{day} 的各产品产量占比", frame, list(frame.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    assert masks == [expected], outcome.text
    if not amounts:
        assert not outcome.facts
        return
    assert outcome.kind == "computed", outcome.text
    assert f"命中 {sum(expected)} / 3 行" in outcome.text
    facts = [f for items in outcome.result.supplemental_facts.values() for f in items]
    assert sorted((float(f.numerator.value), float(f.denominator.value)) for f in facts) == [
        (amount, sum(amounts)) for amount in amounts]
    if op == "!=":
        assert "| A | 10 |" in outcome.text
        assert "| B |" not in outcome.text
        assert facts[0].unit == "%" and facts[0].value == 1


@pytest.mark.parametrize("group", [False, True])
@pytest.mark.parametrize("time_role", [False, True])
async def test_share_excludes_all_timestamps_on_bound_day(monkeypatch, group, time_role):
    from smartbi.services import row_level_qa as qa

    frame = FRAME.assign(日期=["2026-10-01 08:00:00", "2026-10-02 09:00:00", "2026-10-02 15:00:00"])
    meta = [{**META[0], "is_time": True}, *META[1:]] if time_role else META
    excluded = {**DAY_FILTER, "op": "!="}
    masks = []
    apply_filter = qa._apply_filter

    def capture(df, f, *args, **kwargs):
        mask = apply_filter(df, f, *args, **kwargs)
        if f["col"] == "日期":
            masks.append(mask.tolist())
        return mask

    monkeypatch.setattr(qa, "_apply_filter", capture)
    if group:
        plan = {**GROUP_SHARE, "filters": [excluded]}
        question = "日期!=2026-10-02 的各产品产量占比"
    else:
        operation = dict(SHARE_A)
        for name in ("numerator", "denominator"):
            scope = SHARE_A[name]
            operation[name] = {**scope, "filters": [*scope.get("filters", []), excluded]}
        plan = {"intent": "compute", "publish": "exact", "operation": operation}
        question = "日期!=2026-10-02 的产品A产量占总产量多少"
    outcome = await answer_row_level(question, frame, list(frame.columns), _planner(plan, []), meta,
                                     bind_answer=True)
    assert outcome.kind == "computed", outcome.text
    assert masks == [[True, False, False]] * (1 if group else 2), outcome.text
    facts = ([f for items in outcome.result.supplemental_facts.values() for f in items]
             if group else outcome.result.facts)
    assert [(float(f.numerator.value), float(f.denominator.value)) for f in facts] == [(10.5, 10.5)]
    if group:
        assert "命中 1 / 3 行" in outcome.text
    else:
        assert "100.00%" in outcome.text


@pytest.mark.parametrize("side", ["both", "numerator", "denominator", "group"])
@pytest.mark.parametrize("literal", ["2026-10-2", "2026-10-02"])
async def test_share_excluded_day_requires_padded_iso(side, literal):
    frame = FRAME.replace({"日期": {"2026-10-01": "2026-10-03"}})
    meta = [{**META[0], "is_time": True}, *META[1:]]
    excluded = {**DAY_FILTER, "op": "!="}
    boundary = {**excluded, "value": literal}
    if side == "group":
        plan = {**GROUP_SHARE, "filters": [boundary]}
        question = "日期!=2026-10-02 的各产品产量占比"
    else:
        operation = dict(SHARE_A)
        for name in ("numerator", "denominator"):
            scope = SHARE_A[name]
            day = boundary if side in ("both", name) else excluded
            operation[name] = {**scope, "filters": [*scope.get("filters", []), day]}
        plan = {"intent": "compute", "publish": "exact", "operation": operation}
        question = "日期!=2026-10-02 的产品A产量占总产量多少"
    outcome = await answer_row_level(question, frame, list(frame.columns), _planner(plan, []), meta,
                                     bind_answer=True)
    if literal == "2026-10-02":
        assert outcome.kind == "computed", outcome.text
        if side == "group":
            assert "命中 1 / 3 行" in outcome.text and "| A | 10.5 |" in outcome.text
        else:
            assert "100.00%" in outcome.text, outcome.text
    else:
        assert outcome.kind == "refuse" and "2026-10-02" in outcome.text, outcome.text
        assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("wrong", ["numerator", "denominator", "group", None])
async def test_share_excluded_day_requires_named_column(wrong):
    frame = FRAME.assign(交货日期=FRAME["日期"].iloc[::-1].tolist())
    meta = [*META, {"original_name": "交货日期", "is_time": True}]
    operation = dict(SHARE_A)
    for name in ("numerator", "denominator"):
        scope = SHARE_A[name]
        excluded = {**DAY_FILTER, "op": "!=", "col": "交货日期" if wrong == name else "日期"}
        operation[name] = {**scope, "filters": [*scope.get("filters", []), excluded]}
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    question = "日期!=2026-10-02 的产品A产量占总产量多少"
    if wrong == "group":
        plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "op": "!=", "col": "交货日期"}]}
        question = "日期!=2026-10-02 的各产品产量占比"
    outcome = await answer_row_level(question, frame, list(frame.columns), _planner(plan, []), meta,
                                     bind_answer=True)
    if wrong:
        assert outcome.kind == "refuse" and "2026-10-02" in outcome.text, outcome.text
        assert outcome.result is None and not outcome.answer and not outcome.facts
    else:
        assert outcome.kind == "computed" and "100.00%" in outcome.text, outcome.text


@pytest.mark.parametrize("period,bounds", [
    ("10月2日", [{**DAY_FILTER, "op": "=="}]),
    ("≥10月2日", [DAY_FILTER]),
    ("10月2日以后", [DAY_FILTER]),
    ("10月2日至10月3日", [DAY_FILTER, END_FILTER]),
])
@pytest.mark.parametrize("wrong", ["both", "numerator", "denominator", "group", None])
async def test_share_named_date_column(period, bounds, wrong):
    frame = FRAME.rename(columns={"日期": "生产日期"}).assign(交货日期=FRAME["日期"].iloc[::-1].tolist())
    meta = [{"original_name": col, "is_time": True} for col in ("生产日期", "交货日期")] + META[1:]
    operation = dict(SHARE_A)
    for name in ("numerator", "denominator"):
        scope = SHARE_A[name]
        col = "交货日期" if wrong in ("both", name) else "生产日期"
        filters = [{**item, "col": col} for item in bounds]
        operation[name] = {**scope, "filters": [*scope.get("filters", []), *filters]}
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    question = "生产日期" + period + "产品A产量占总产量多少"
    if wrong == "group":
        plan = {**GROUP_SHARE, "filters": [{**item, "col": "交货日期"} for item in bounds]}
        question = "生产日期" + period + "各产品产量分别占多少"
    outcome = await answer_row_level(question, frame, list(frame.columns), _planner(plan, []), meta,
                                     bind_answer=True)
    if wrong:
        assert outcome.kind == "refuse", outcome.text
        assert "10月2日" in outcome.text and outcome.result is None
        assert not outcome.answer and not outcome.facts
    else:
        assert outcome.kind == "computed" and "19.80" in outcome.text


@pytest.mark.parametrize("period,start,end,total_start,total_end,expected", [
    ("10月1日至10月2日", "2026-10-01", "2026-10-02", "2025-10-01", "2026-10-02", None),
    ("10月1日至10月2日", "2026-10-01", "2026-10-02", "2026-10-01", "2027-10-02", None),
    ("10月1日至10月2日", "2026-10-01", "2026-10-02", "2026-10-01", "2026-10-02", "43.36%"),
    ("12月31日至1月1日", "2025-12-31", "2026-01-01", "2025-12-31", "2026-01-01", "25.00%"),
    ("≥10月1日", "2026-10-01", None, "2025-10-01", None, None),
    ("10月1日", "2026-10-01", None, "2025-10-01", None, None),
])
async def test_share_same_calendar_bounds(period, start, end, total_start, total_end, expected):
    frame = pd.concat([FRAME, pd.DataFrame([
        {"日期": "2025-10-01", "产品": "B", "产量": 60.0},
        {"日期": "2025-12-31", "产品": "A", "产量": 1.0},
        {"日期": "2026-01-01", "产品": "B", "产量": 3.0},
        {"日期": "2027-10-02", "产品": "B", "产量": 10.0},
    ])], ignore_index=True)
    operation = dict(SHARE_A)
    for name, first, last in (("numerator", start, end), ("denominator", total_start, total_end)):
        scope = SHARE_A[name]
        filters = [*scope.get("filters", []), {**DAY_FILTER, "value": first,
                                             "op": "==" if period == "10月1日" else ">="}]
        if last:
            filters.append({**END_FILTER, "value": last})
        operation[name] = {**scope, "filters": filters}
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    outcome = await answer_row_level(period + "产品A产量占总产量的百分比", frame, list(frame.columns),
                                     _planner(plan, []), META, bind_answer=True)
    if expected:
        assert outcome.kind == "computed" and expected in outcome.text, outcome.text
    else:
        assert outcome.kind == "refuse" and "10月" in outcome.text, outcome.text
        assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("field,accepted", [("生产日期", False), ("日期", True), ("", True)])
async def test_share_window_respects_explicit_date_field(field, accepted):
    frame = FRAME.assign(生产日期=FRAME["日期"].iloc[::-1].tolist())
    meta = [{**META[0], "is_time": True}, *META[1:]]
    window = {"col": "日期", "start": "2026-10-02", "end": "2026-10-03"}
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "window": window}}
    outcome = await answer_row_level(field + "10月2日至10月3日产品A产量占总产量多少", frame,
                                     list(frame.columns), _planner(plan, []), meta, bind_answer=True)
    if accepted:
        assert outcome.kind == "computed" and "19.80" in outcome.text
    else:
        assert outcome.kind == "refuse" and outcome.result is None and not outcome.facts


@pytest.mark.parametrize("side", ["both", "numerator", "denominator", "group"])
@pytest.mark.parametrize("lower,upper", [("<=", "<="), (">=", ">="), ("<=", ">="), (">", "<="), (">=", "<")])
async def test_share_refuses_wrong_range_bounds(side, lower, upper):
    wrong = [{**DAY_FILTER, "op": lower}, {**END_FILTER, "op": upper}]
    operation = dict(SHARE_A)
    for name in ("numerator", "denominator"):
        scope = SHARE_A[name]
        bounds = wrong if side in ("both", name) else [DAY_FILTER, END_FILTER]
        operation[name] = {**scope, "filters": [*scope.get("filters", []), *bounds]}
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    if side == "group":
        plan = {**GROUP_SHARE, "filters": wrong}
    question = "各产品产量分别占多少" if side == "group" else "产品A产量占总产量多少"
    outcome, calls = await _ask("10月2日至10月3日" + question, plan)
    assert outcome.kind == "refuse", outcome.text
    assert len(calls) == 1 and "10月" in outcome.text
    assert "43.36" not in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("bounds", [
    {"filters": [END_FILTER, DAY_FILTER]},
    {"window": {"col": "日期", "start": "2026-10-02", "end": "2026-10-03"}},
])
async def test_share_accepts_closed_range(bounds):
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, **bounds}}
    meta = [{**META[0], "is_time": True}, *META[1:]]
    outcome = await answer_row_level("10月2日至10月3日产品A产量占总产量多少", FRAME, list(FRAME.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == "computed", outcome.text
    assert "19.80" in outcome.text and "43.36" not in outcome.text


async def test_share_refuses_range_split_between_columns():
    frame = FRAME.assign(交货日期=FRAME["日期"])
    plan = {**GROUP_SHARE, "filters": [DAY_FILTER, {**END_FILTER, "col": "交货日期"}]}
    outcome = await answer_row_level("10月2日至10月3日各产品产量分别占多少", frame, list(frame.columns),
                                     _planner(plan, []), META, bind_answer=True)
    assert outcome.kind == "refuse", outcome.text
    assert "10月3日" in outcome.text and outcome.result is None


@pytest.mark.parametrize("period,missing", [
    ("10月2日以前", "10月2日"),
    ("2025年10月2日以后", "2025年10月2日"),
    ("10月2日至10月3日", "10月3日"),
])
async def test_share_requires_each_explicit_date(period, missing):
    outcome, _ = await _ask(period + "各产品产量分别占多少", {**GROUP_SHARE, "filters": [DAY_FILTER]})
    assert outcome.kind == "refuse", outcome.text
    assert missing in outcome.text and outcome.result is None


@pytest.mark.parametrize("period,bounds", [
    ("10月2日", [{**DAY_FILTER, "op": "=="}]),
    ("10月2日至10月3日", [DAY_FILTER, END_FILTER]),
])
async def test_share_whole_table_denominator(period, bounds):
    numerator = SHARE_A["numerator"]
    operation = {**SHARE_A, "numerator": {**numerator, "filters": [*numerator["filters"], *bounds]}}
    outcome, calls = await _ask(period + "产品A产量占整张表总产量多少", {
        "intent": "compute", "publish": "exact", "operation": operation,
    })
    assert outcome.kind == "computed", outcome.text
    assert len(calls) == 1 and "13.99" in outcome.text  # 5 / 35.75
    assert "19.80" not in outcome.text and "43.36" not in outcome.text


@pytest.mark.parametrize("subject,total,common", [
    ("10月2日产品A产量", "整张表总产量", []),
    ("10月2日产品A产量", "整张表总产量", [{**DAY_FILTER, "op": "=="}]),
    ("产品A产量", "整张表10月2日总产量", []),
])
async def test_share_whole_table_denominator_rejects_wrong_scope(subject, total, common):
    outcome, _ = await _ask(subject + "占" + total + "多少", {
        "intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": common},
    })
    assert outcome.kind == "refuse", outcome.text
    assert "10月2日" in outcome.text and outcome.result is None


@pytest.mark.parametrize("side", ["numerator", "denominator"])
async def test_share_refuses_day_bound_on_only_one_side(side):
    scope = SHARE_A[side]
    operation = {**SHARE_A, side: {**scope, "filters": [*scope.get("filters", []), DAY_FILTER]}}
    outcome, calls = await _ask("10月2日以后产品A产量占总产量多少", {
        "intent": "compute", "publish": "exact", "operation": operation,
    })
    assert outcome.kind == "refuse", outcome.text
    assert len(calls) == 1 and "10月2日" in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("plan", [
    {"operation": {**SHARE_A, "filters": [REVERSED_DAY]}},
    {**GROUP_SHARE, "filters": [DAY_FILTER]},
    {"operation": {**SHARE_A, "filters": [{**DAY_FILTER, "op": "!="}]}},
    {"operation": {**SHARE_A, "window": {"col": "日期", "end": "2026-10-02"}}},
])
async def test_share_refuses_non_exact_single_day(plan):
    question = "10月2日各产品产量分别占多少" if plan.get("include_group_share") else "10月2日产品A产量占总产量多少"
    outcome, calls = await _ask(question, {"intent": "compute", "publish": "exact", **plan})
    assert outcome.kind == "refuse", outcome.text
    assert len(calls) == 1 and "10月2日" in outcome.text
    assert "43.36" not in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("filters", [
    [{**DAY_FILTER, "op": "=="}],
    [DAY_FILTER, REVERSED_DAY],
])
async def test_share_accepts_exact_single_day(filters):
    outcome, _ = await _ask("10月2日产品A产量占总产量多少", {
        "intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": filters},
    })
    assert outcome.kind == "computed", outcome.text
    assert "19.80" in outcome.text and "43.36" not in outcome.text


@pytest.mark.parametrize("num_op,den_op,role,first_day,expected", [
    ("==", "contains", "is_time", "2026年10月2日", None),
    ("contains", "==", "is_time", "2026年10月2日", None),
    ("contains", "contains", "is_time", "2026年10月2日", "43.36%"),
    ("==", "==", "is_time", "2026年10月2日", "19.80%"),
    ("contains", "contains", "is_dimension", "2026年10月2日", None),
    ("==", "==", "is_dimension", "2026年10月2日", None),
    ("==", "contains", "is_time", "10月1日", "19.80%"),
    ("contains", "==", "is_time", "10月1日", "19.80%"),
])
async def test_share_day_operator_scope(num_op, den_op, role, first_day, expected):
    frame = FRAME.assign(日期=[first_day, "10月2日", "10月2日"])
    meta = [{"original_name": "日期", role: True}, *META[1:]]
    day = {"col": "日期", "value": "10月2日"}
    operation = {
        "kind": "share",
        "numerator": {"col": "产量", "filters": [
            *SHARE_A["numerator"]["filters"], {**day, "op": num_op}]},
        "denominator": {"col": "产量", "filters": [{**day, "op": den_op}]},
    }
    calls = []
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    outcome = await answer_row_level("10月2日产品A产量占总产量多少", frame, list(frame.columns),
                                     _planner(plan, calls), meta, bind_answer=True)
    assert len(calls) == 1
    if expected is None:
        assert outcome.kind == "refuse" and "10月2日" in outcome.text, outcome.text
        assert not outcome.answer and not outcome.facts and outcome.result is None
    else:
        assert outcome.kind == "computed" and expected in outcome.text, outcome.text


@pytest.mark.parametrize("numerator_day,denominator_day", [
    ("2026-10-02", "2026-10-02"),
    ("2026-10-2", "2026-10-2"),
    ("2026-10-2", "2026-10-02"),
    ("2026-10-02", "2026-10-2"),
])
async def test_share_contains_day_prefix_collision(numerator_day, denominator_day):
    frame = pd.DataFrame([
        {"日期": "2026-10-02", "产品": "A", "产量": 1},
        {"日期": "2026-10-02", "产品": "B", "产量": 3},
        {"日期": "2026-10-20", "产品": "A", "产量": 30},
        {"日期": "2026-10-29", "产品": "B", "产量": 10},
    ])
    day = {**DAY_FILTER, "op": "contains"}
    operation = {
        "kind": "share",
        "numerator": {"col": "产量", "filters": [
            *SHARE_A["numerator"]["filters"], {**day, "value": numerator_day}]},
        "denominator": {"col": "产量", "filters": [{**day, "value": denominator_day}]},
    }
    calls = []
    plan = {"intent": "compute", "publish": "exact", "operation": operation}
    outcome = await answer_row_level("10月2日产品A产量占总产量多少", frame, list(frame.columns),
                                     _planner(plan, calls), META, bind_answer=True)
    assert len(calls) == 1
    if numerator_day == denominator_day == "2026-10-02":
        assert outcome.kind == "computed" and "25.00%" in outcome.text, outcome.text
    else:
        assert outcome.kind == "refuse" and "10月2日" in outcome.text, outcome.text
        assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("literal,other", [
    ("1月2日", "11月2日"), ("2月2号", "12月2号"),
    ("October 2", "October 20"), ("2 ottobre", "12 ottobre"),
])
@pytest.mark.parametrize("op", ["contains", "=="])
async def test_share_day_substring_collision(literal, other, op):
    frame = pd.DataFrame([
        {"日期": literal, "产品": "A", "产量": 1},
        {"日期": literal, "产品": "B", "产量": 3},
        {"日期": other, "产品": "A", "产量": 6},
    ])
    meta = [{**META[0], "is_time": True}, *META[1:]]
    day = {**DAY_FILTER, "op": op, "value": literal}
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": [day]}}
    outcome = await answer_row_level(f"{literal} 产品A产量占总产量多少", frame, list(frame.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    if op == "contains":
        assert outcome.kind == "refuse" and literal in outcome.text, outcome.text
        assert not outcome.answer and not outcome.facts and outcome.result is None
    else:
        assert outcome.kind == "computed" and "25.00%" in outcome.text, outcome.text


@pytest.mark.parametrize("op", ["<", "<=", ">", ">=", "!="])
@pytest.mark.parametrize("canonical,short", [("2026-10-01", "2026-10-1"), ("2026-09-01", "2026-9-01")])
@pytest.mark.parametrize("side", ["both", "numerator", "denominator"])
async def test_share_refuses_unpadded_comparison(op, canonical, short, side):
    operation = dict(SHARE_A)
    for name in ("numerator", "denominator"):
        scope = SHARE_A[name]
        boundary = {**DAY_FILTER, "op": op, "value": short if side in ("both", name) else canonical}
        operation[name] = {**scope, "filters": [*scope.get("filters", []), boundary]}
    outcome, calls = await _ask(f"日期{op}{canonical}产品A产量占总产量多少", {
        "intent": "compute", "publish": "exact", "operation": operation,
    })
    assert len(calls) == 1
    assert outcome.kind == "refuse" and canonical in outcome.text, outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("side", ["both", "numerator", "denominator", "group"])
@pytest.mark.parametrize("literal", ["2026年10月1日", "10月1日", "October 1, 2026"])
async def test_share_refuses_non_iso_comparison_on_time_column(side, literal):
    boundary = {**DAY_FILTER, "op": "<=", "value": literal}
    if side == "group":
        plan = {**GROUP_SHARE, "filters": [boundary]}
        question = "各产品产量分别占多少"
    else:
        operation = dict(SHARE_A)
        for name in ("numerator", "denominator"):
            scope = SHARE_A[name]
            limit = boundary if side in ("both", name) else {**boundary, "value": "2026-10-01"}
            operation[name] = {**scope, "filters": [*scope.get("filters", []), limit]}
        plan = {"intent": "compute", "publish": "exact", "operation": operation}
        question = "产品A产量占总产量多少"
    meta = [{**META[0], "is_time": True}, *META[1:]]
    outcome = await answer_row_level(f"日期<={literal} {question}", FRAME, list(FRAME.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == "refuse" and literal in outcome.text, outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


async def test_share_padded_comparison_includes_first_day_only():
    operation = {**SHARE_A, "filters": [{**DAY_FILTER, "op": "<=", "value": "2026-10-01"}]}
    outcome, _ = await _ask("日期<=2026-10-01产品A产量占总产量多少", {
        "intent": "compute", "publish": "exact", "operation": operation,
    })
    assert outcome.kind == "computed" and "100.00%" in outcome.text, outcome.text


async def test_share_accepts_common_day_contains():
    operation = {**SHARE_A, "filters": [{**DAY_FILTER, "op": "contains"}]}
    outcome, _ = await _ask("10月2日产品A产量占总产量多少", {
        "intent": "compute", "publish": "exact", "operation": operation,
    })
    assert outcome.kind == "computed", outcome.text
    assert "19.80" in outcome.text


@pytest.mark.parametrize("question", [
    "10月2日以后各产品产量分别占多少",
    "各产品的产量占总产量的百分比，只统计10月2日以后。",
])
@pytest.mark.parametrize("plan", [
    GROUP_SHARE,
    {"intent": "compute", "publish": "exact", "operation": SHARE_A},
])
async def test_share_cannot_publish_when_planner_drops_explicit_day(question, plan):
    outcome, calls = await _ask(question, plan)
    assert outcome.kind == "refuse", outcome.text
    assert len(calls) == 1 and "10月2日" in outcome.text
    assert not outcome.answer and not outcome.facts and outcome.result is None


@pytest.mark.parametrize("col", ["客户", "渠道"])
@pytest.mark.parametrize("role", [None, {}, {"is_dimension": False, "is_measure": False}])
async def test_share_rejects_iso_labels_without_date_metadata(col, role):
    frame = FRAME.assign(**{col: DAY_FILTER["value"]})
    meta = None if role is None else [*META, {"original_name": col, **role}]
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "col": col}]}
    outcome = await answer_row_level("10月2日以后各产品产量分别占多少", frame, list(frame.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == "refuse" and "10月2日" in outcome.text, outcome.text
    assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("col", ["编码", "SKU日期", "节假日", "产品", "客户", "累计时间", "日期"])
async def test_share_iso_filter_requires_date_role(col):
    frame = FRAME.assign(编码="2026-10-02", SKU日期="2026-10-02", 节假日="2026-10-02",
                         客户="2026-10-02", 累计时间="2026-10-02")
    if col == "产品":
        frame["产品"] = ["2026-10-03", "2026-10-02", "2026-10-03"]
    meta = [*META, {"original_name": "累计时间", "is_measure": True},
            {"original_name": "客户", "is_dimension": True}]
    plan = {**GROUP_SHARE, "filters": [{**DAY_FILTER, "col": col}]}
    outcome = await answer_row_level("10月2日以后各产品产量分别占多少", frame, list(frame.columns),
                                     _planner(plan, []), meta, bind_answer=True)
    if col == "日期":
        assert outcome.kind == "computed", outcome.text
        shares = [f for group in outcome.result.supplemental_facts.values() for f in group]
        assert sorted((float(f.numerator.value), float(f.denominator.value)) for f in shares) == [
            (5, 25.25), (20.25, 25.25),
        ]
    else:
        assert outcome.kind == "refuse" and "10月2日" in outcome.text, outcome.text
        assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("plan", [
    {**GROUP_SHARE, "filters": [DAY_FILTER]},
    {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": [DAY_FILTER]}},
])
async def test_share_scoped_to_explicit_day_uses_filtered_total(plan):
    outcome, _ = await _ask("10月2日以后各产品产量分别占多少", plan)
    assert outcome.kind == "computed", outcome.text
    if plan.get("include_group_share"):
        shares = [fact for group in outcome.result.supplemental_facts.values() for fact in group]
        assert sorted((float(f.numerator.value), float(f.denominator.value)) for f in shares) == [
            (5, 25.25), (20.25, 25.25),
        ]
    else:
        assert "19.80" in outcome.text
    assert "43.36" not in outcome.text


@pytest.mark.parametrize("period,start,end", [
    ("10月2日-2026-10-03", "2025-10-02", "2026-10-03"),
    ("2026-10-02-10月3日", "2026-10-02", "2027-10-03"),
    ("10月2日至10月3日", "2025-10-02", "2026-10-03"),
])
async def test_implicit_year_cannot_expand_share_interval(period, start, end):
    frame = pd.concat([FRAME, pd.DataFrame([
        {"日期": "2025-10-02", "产品": "B", "产量": 70.0},
        {"日期": "2026-10-03", "产品": "A", "产量": 8.0},
        {"日期": "2027-10-03", "产品": "B", "产量": 90.0},
    ])], ignore_index=True)
    bounds = [{**DAY_FILTER, "value": start}, {**END_FILTER, "value": end}]
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "filters": bounds}}
    outcome = await answer_row_level(period + " 产品A产量占总产量多少", frame,
                                     list(frame.columns), _planner(plan, []), META, bind_answer=True)
    assert outcome.kind == "refuse", outcome.text
    assert outcome.result is None and not outcome.answer and not outcome.facts


@pytest.mark.parametrize("suffix,kind", [("", "computed"), ("，只看10月2日", "refuse")])
async def test_explicit_product_code_is_not_a_day(suffix, kind):
    frame = FRAME.assign(产品编号=["2026-10-02", "2026-10-03", "2026-10-02"])
    meta = [*META, {"original_name": "产品编号", "is_dimension": True}]
    numerator = {"col": "产量", "filters": [{"col": "产品编号", "op": "==", "value": "2026-10-02"}]}
    plan = {"intent": "compute", "publish": "exact", "operation": {**SHARE_A, "numerator": numerator}}
    outcome = await answer_row_level("产品编号为 2026-10-02 的产量占总产量多少" + suffix, frame,
                                     list(frame.columns), _planner(plan, []), meta, bind_answer=True)
    assert outcome.kind == kind, outcome.text
    if kind == "computed":
        assert "43.36%" in outcome.text


def test_percentage_with_date_is_already_refused_at_fixed_rollup_entry():
    _assert_rollup_refuses_without_a_number("各产品的产量占总产量的百分比，只统计10月2日以后。")


async def test_c6_stream_never_publishes_unfiltered_shares(monkeypatch):
    from tests.test_upload_daily_ask import assert_complete, post

    monkeypatch.setattr("smartbi.services.row_level_qa._PLAN_CACHE", {})
    events, done, _, planner = await post(
        monkeypatch, "10月2日以后各产品产量分别占多少", FRAME.to_dict("records"),
        plans=[GROUP_SHARE], answer="43.36% / 56.64%", locale="zh-CN",
    )
    assert_complete(events, done)
    assert planner and "10月2日" in done["answer"]
    assert not done["charts"] and "%" not in done["answer"]
