"""Regression tests for WeiMei demo Q&A bugs (2026-12-28)."""

import json
from types import SimpleNamespace

import pandas as pd
import pytest

from smartbi.services import ask_chart_context as acc
from smartbi.services import row_level_qa as rl
from smartbi.services.food_context_bridge import FoodContextBridge
from smartbi.services.upload_answer_binding import ExecutedSelection, _render_selected


def _plan_daily_df() -> pd.DataFrame:
    return pd.DataFrame([
        {"日期": "2026-10-05", "原表计划品项数": 10, "已产出计划品项数": 9, "计划品项达成率": 0.90},
        {"日期": "2026-10-06", "原表计划品项数": 10, "已产出计划品项数": 8, "计划品项达成率": 0.80},
        {"日期": "2026-10-12", "原表计划品项数": 10, "已产出计划品项数": 5, "计划品项达成率": 0.50},
        {"日期": "2026-10-19", "原表计划品项数": 0, "已产出计划品项数": 0, "计划品项达成率": None},
    ])


def _yield_daily_df() -> pd.DataFrame:
    return pd.DataFrame([
        {"日期": "2026-10-05", "批次数": 4, "良品kg": 950.0, "废品kg": 30.0, "次品kg": 20.0,
         "出成率(良品/(良品+废品+次品))": 0.95},
        {"日期": "2026-10-07", "批次数": 3, "良品kg": 902.0, "废品kg": 68.0, "次品kg": 30.0,
         "出成率(良品/(良品+废品+次品))": 0.902},
    ])


@pytest.mark.asyncio
async def test_ask_chart_context_prompt_excludes_standalone_extremum_questions(monkeypatch):
    from common import llm_router

    captured = {}

    async def fake_choose(messages, choices, *, name):
        captured["messages"] = messages
        captured["choices"] = choices
        captured["name"] = name
        return {"chart_categories": 0.05, "other": 0.95}

    monkeypatch.setattr(llm_router, "call_decision_choice", fake_choose)
    ctx = acc.AskChartContext(session_id="s1", upload_id=5334, chart=None)
    res = await acc.answer_chart_context("那一周计划品相达成率最低，是多少", ctx, "s1", 5334, "zh-CN")
    assert res is None
    assert captured["name"] == "ask_chart_context"
    assert [k for k, _ in captured["choices"]] == ["chart_categories", "other"]
    assert "ranking" in captured["choices"][1][1].lower()
    assert "那一周" in captured["choices"][1][1]


@pytest.mark.asyncio
async def test_planner_driven_week_rollup_works_with_typos_without_sentence_regex():
    df = _plan_daily_df()
    plan = {
        "intent": "compute",
        "publish": "exact",
        "group_by": [rl.WEEK_ROLLUP_COL],
        "metrics": [{
            "name": "计划品项达成率",
            "func": "ratio",
            "num": ["已产出计划品项数"],
            "den": ["原表计划品项数"],
        }],
        "sort_by": "计划品项达成率",
        "descending": False,
        "limit": 1,
    }
    prompts = []

    async def fake_llm(prompt, _system):
        prompts.append(prompt)
        return json.dumps(plan, ensure_ascii=False)

    out = await rl.answer_row_level(
        "那一周计划品相达成率最低，是多少", df, list(df.columns), fake_llm, bind_answer=True,
    )
    assert out.kind == "computed"
    assert out.result is not None
    assert out.result.rows[0][0] == "2026-W42"
    assert pytest.approx(out.result.rows[0][1], rel=1e-4) == 0.50
    assert rl.WEEK_ROLLUP_COL in prompts[0]
    assert "那一周=哪一周" in prompts[0]


@pytest.mark.asyncio
async def test_planner_driven_month_filter_works_for_italian_question():
    df = _yield_daily_df()
    plan = {
        "intent": "compute",
        "publish": "exact",
        "filters": [{"col": rl.MONTH_SCOPE_COL, "op": "==", "value": 10}],
        "columns": ["日期", "出成率(良品/(良品+废品+次品))", "废品kg"],
        "sort_by": "出成率(良品/(良品+废品+次品))",
        "descending": False,
        "limit": 1,
    }
    prompts = []

    async def fake_llm(prompt, _system):
        prompts.append(prompt)
        return json.dumps(plan, ensure_ascii=False)

    out = await rl.answer_row_level(
        "In quale giorno di ottobre la resa è stata più bassa e quanti kg di scarto ci sono stati?",
        df, list(df.columns), fake_llm, bind_answer=True,
    )
    assert out.kind == "computed"
    assert out.result is not None
    assert out.result.rows[0][0] == "2026-10-07"
    assert rl.MONTH_SCOPE_COL in prompts[0]
    assert "resa" in prompts[0] and "scarto" in prompts[0]


def test_materialize_calendar_columns_refuses_cross_year_month():
    cross = pd.DataFrame([
        {"日期": "2025-10-01", "良品kg": 10.0},
        {"日期": "2026-10-01", "良品kg": 20.0},
    ])
    out = rl._materialize_planner_calendar_columns(
        cross, {"filters": [{"col": rl.MONTH_SCOPE_COL, "op": "==", "value": 10}]}, None,
    )
    assert rl.MONTH_SCOPE_COL not in out.columns


def test_render_selected_deduplicates_identical_total_lines():
    op = rl.UploadOperand(
        scope=rl.UploadScope(col="用量(卷)", filters=(("月份(按日期折算)", "==", 10),)),
        unit="卷", matched_rows=52, valid_rows=52, value=133, covered_dates=("2026-10-01", "2026-10-31"),
    )
    f1 = rl.UploadFact(
        id="f1", sheet=5321, source_fingerprint="fp", operation="sum",
        numerator=op, denominator=None, value=133, unit="卷", precision=2,
        group=(), coverage="all", source_dates=None, unavailable=None,
    )
    f2 = rl.UploadFact(
        id="f2", sheet=5321, source_fingerprint="fp", operation="sum",
        numerator=op, denominator=None, value=133, unit="卷", precision=2,
        group=(), coverage="all", source_dates=None, unavailable=None,
    )
    sel = ExecutedSelection(id="s1", scope={}, facts=(f1, f2))
    res = rl.ExecResult(columns=["用量(卷)"], rows=[[133]], total_rows=52, matched_rows=52, facts=[f1, f2])
    rendered = _render_selected(sel, res, "zh-CN")
    assert rendered.count("133.00 卷") == 1


@pytest.mark.asyncio
async def test_food_context_bridge_uses_retrieve_not_search():
    calls = []

    class FakeRetriever:
        async def retrieve(self, query, top_k=3):
            calls.append((query, top_k))
            return [SimpleNamespace(content="GB 2760 食品添加剂使用标准")]

    bridge = FoodContextBridge()
    bridge._initialized = True
    bridge._kb_available = True
    bridge._retriever = FakeRetriever()
    bridge._ner_service = SimpleNamespace(extract_entities=lambda _text: [{"entity": "鸡肉", "type": "INGREDIENT"}])

    res = await bridge.get_entity_enriched_context(["鸡肉", "产量"], [{"鸡肉": "100kg"}])
    assert len(calls) == 1
    assert any("GB 2760" in r for r in res["regulations"])


def test_validate_plan_reweights_mean_on_plan_item_rate_column():
    df = _plan_daily_df()
    df[rl.WEEK_ROLLUP_COL] = ["2026-W41", "2026-W41", "2026-W42", "2026-W43"]
    vplan = rl.validate_plan({
        "intent": "compute",
        "group_by": [rl.WEEK_ROLLUP_COL],
        "metrics": [{"name": "计划品项达成率", "func": "mean", "col": "计划品项达成率"}],
        "sort_by": "计划品项达成率",
        "descending": False,
        "limit": 1,
    }, df)
    assert vplan["metrics"][0]["func"] == "ratio"
    assert vplan["metrics"][0]["num"] == ["已产出计划品项数"]
    assert vplan["metrics"][0]["den"] == ["原表计划品项数"]
    assert vplan["metrics"][0]["reweighted_from"] == "计划品项达成率"

