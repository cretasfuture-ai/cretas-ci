"""Selected upload totals through both authenticated HTTP routes."""
import pandas as pd
import pytest

from tests.analysis_cache_fixtures import MemoryCache
from tests.test_upload_daily_ask import assert_complete, post
from tests.test_upload_r9_overview_permission import _route
from tests.test_weimei_retest_r4 import _clean_agg_cache  # noqa: F401


ROWS = [{"产品": "甲", "产量(袋)": 1000, "计划产量(袋)": 10},
        {"产品": "乙", "产量(袋)": 420, "计划产量(袋)": 30}]
QUESTION = "请按整张表汇总两条记录的产量(袋)，总共多少袋？"


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question,rows,total,unit", [
    (QUESTION, ROWS, "1,420", "袋"),
    ("按全表汇总3条记录的重量（kg）,总共多少kg?", [{"重量(kg)": n} for n in (7, 16, 8)], "31", "kg"),
    ("按全表汇总产量(袋)，总共多少袋", ROWS, "1,420", "袋"),
])
async def test_exact_total(monkeypatch, stream, question, rows, total, unit):
    answer, calls, _ = await _route(monkeypatch, question, rows, {"intent": "none"},
                                    granted=True, stream=stream)
    assert total in answer and unit in answer, answer
    assert not calls


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    QUESTION.replace("两条", "三条"),
    QUESTION.replace("多少袋", "多少箱"),
    QUESTION.replace("袋", "箱"),
    QUESTION.replace(")", "）"),
    QUESTION.replace("产量", "实际产量"),
    QUESTION + "仅限甲",
    "按不存在的车间汇总产量(袋)",
])
async def test_no_unconditional_sum(monkeypatch, stream, question):
    answer, _, wire = await _route(monkeypatch, question, ROWS, {"intent": "none"},
                                   granted=True, stream=stream)
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("extra", [{"单位": "箱"}, {"产量（袋）": 7}])
async def test_conflicting_source(monkeypatch, stream, extra):
    rows = [{**row, **extra} for row in ROWS]
    answer, _, _ = await _route(monkeypatch, QUESTION, rows, {"intent": "none"},
                                granted=True, stream=stream)
    assert "1,420" not in answer and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("extra", [{}, {"单位": "袋"}])
async def test_good_count_exact_unit(monkeypatch, stream, extra):
    rows = [{"良品数(袋)": n, **extra} for n in (1000, 420)]
    answer, calls, _ = await _route(monkeypatch, QUESTION.replace("产量", "良品数"), rows,
                                    {"intent": "none"}, granted=True, stream=stream)
    assert "1,420.00 袋" in answer, answer
    assert not calls


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("row_units", [("箱", "箱"), ("袋", "箱")])
@pytest.mark.parametrize("field", [
    "良品数", "废品数", "件数", "批数", "良品数明细", "废品数明细", "包装件数明细", "生产批数明细",
    "pezzi", "PEZZI",
])
async def test_count_conflicting_units(monkeypatch, stream, row_units, field):
    from smartbi.api.chat import _whole_table_total

    rows = [{f"{field}(袋)": n, "单位": unit} for n, unit in zip((1000, 420), row_units)]
    question = QUESTION.replace("产量", field)
    answer, _, wire = await _route(monkeypatch, question, rows,
                                   {"intent": "none"}, granted=True, stream=stream)
    assert all("1,420" not in text and "1420" not in text for text in (answer, wire)), answer
    assert _whole_table_total(question, pd.DataFrame(rows))[0] == question


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("field", ["废品数", "良品数明细", "废品数明细", "当天废品数明细", "pezzi", "PEZZI"])
async def test_scrap_count_matching_units(monkeypatch, stream, field):
    rows = [{f"{field}(袋)": n, "单位": "袋"} for n in (1000, 420)]
    answer, calls, _ = await _route(monkeypatch, QUESTION.replace("产量", field), rows,
                                    {"intent": "none"}, granted=True, stream=stream)
    assert "1,420.00" in answer, answer
    assert not calls


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("field", ["金额", "单价"])
async def test_restricted_column(monkeypatch, stream, field):
    rows = [{"产品": row["产品"], f"{field}(元)": row["产量(袋)"]} for row in ROWS]
    question = QUESTION.replace("产量", field).replace("袋", "元")
    if field == "金额":
        answer, _, _ = await _route(monkeypatch, question, rows, {"intent": "none"},
                                    granted=True, stream=stream)
        assert "1,420" in answer
    _, calls, wire = await _route(monkeypatch, question, rows, {"intent": "none"},
                                  granted=False, stream=stream)
    assert all("1,420" not in text and "1420" not in text and "1000" not in text for text in [wire, *calls])


async def test_cached_total_is_bound_to_question_and_rows(monkeypatch):
    cache = MemoryCache()
    for rows, question, expected, hit in [
        (ROWS, QUESTION, "1,420", False),
        (ROWS, QUESTION, "1,420", True),
        (ROWS, QUESTION.replace("两条", "四条"), None, False),
        ([ROWS[0], {**ROWS[1], "产量(袋)": 802}], QUESTION, "1,802", False),
    ]:
        events, done, prompts, calls = await post(monkeypatch, question, rows, cache=cache)
        assert_complete(events, done)
        assert bool(done.get("cacheHit")) == hit
        if expected:
            assert expected in done["answer"] and not prompts and not calls
        else:
            assert "1,420" not in done["answer"]
