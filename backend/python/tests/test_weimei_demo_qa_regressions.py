"""Regression tests for WeiMei demo Q&A bugs (2026-12-28)."""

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
        {"日期": "2026-10-08", "批次数": 0, "良品kg": 0.0, "废品kg": 0.0, "次品kg": 0.0,
         "出成率(良品/(良品+废品+次品))": 0.0},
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
@pytest.mark.parametrize("question", [
    "那一周计划品相达成率最低，是多少",
    "那一周计划品相达成率最低",
    "10月那一周计划品相达成率最低，是多少？",
])
async def test_week_rollup_plan_handles_na_and_pinxiang_typos(question):
    df = _plan_daily_df()

    async def fail_llm(_p, _s):
        raise AssertionError("Deterministic weekly rollup should not call LLM")

    out = await rl.answer_row_level(
        question, df, list(df.columns), fail_llm, bind_answer=True,
    )
    assert out.kind == "computed"
    assert out.direct_computed is True
    assert out.answer is not None
    assert "2026-W42" in out.answer
    assert "50.00%" in out.answer
    assert len(out.charts) == 1
    assert out.charts[0]["title"] == "各周计划品项达成率"


@pytest.mark.asyncio
async def test_daily_yield_rank_only_fast_path_when_bound():
    df = _yield_daily_df()

    async def fail_llm(_p, _s):
        raise AssertionError("Bound standalone yield extremum should hit fast path")

    out = await rl.answer_row_level(
        "10月哪天出成率最低", df, list(df.columns), fail_llm, bind_answer=True,
    )
    assert out.kind == "computed"
    assert out.direct_computed is True
    assert out.answer == "2026-10-07，出成率最低，为 90.20%。"
    # Stopped day (2026-10-08, 0 batches, 0.0%) must be excluded.
    assert "2026-10-08" not in out.answer
    assert len(out.charts) == 1
    assert out.charts[0]["title"] == "每日出成率"

    # When bind_answer=False (legacy unit test contract), planner still runs.
    called = []

    async def stub_llm(_p, _s):
        called.append(True)
        return "not json"

    out_unbound = await rl.answer_row_level(
        "哪天出成率最低", df, list(df.columns), stub_llm, bind_answer=False,
    )
    assert called == [True]
    assert out_unbound.kind == "uncomputed"


def test_extract_calendar_month_supports_italian_and_english():
    df = _yield_daily_df()
    out_it, cross_it = rl._with_calendar_columns(
        df, "In quale giorno di ottobre la resa è stata più bassa?", None,
    )
    assert cross_it is False
    assert rl.MONTH_SCOPE_COL in out_it.columns
    assert list(out_it[rl.MONTH_SCOPE_COL]) == [10, 10, 10]

    out_en, _ = rl._with_calendar_columns(
        df, "Which day in October had the lowest yield?", None,
    )
    assert rl.MONTH_SCOPE_COL in out_en.columns

    # Multi-month question must NOT pick a single month.
    out_both, _ = rl._with_calendar_columns(
        df, "Compare October and November yield", None,
    )
    assert rl.MONTH_SCOPE_COL not in out_both.columns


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
