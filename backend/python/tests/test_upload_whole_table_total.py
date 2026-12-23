"""Selected upload totals through both authenticated HTTP routes."""
import re

import pandas as pd
import pytest

from tests.analysis_cache_fixtures import MemoryCache
from tests.test_upload_daily_ask import assert_complete, post
from tests.test_upload_r9_overview_permission import _route as _raw_route
from tests.test_weimei_retest_r4 import _clean_agg_cache  # noqa: F401


ROWS = [{"产品": "甲", "产量(袋)": 1000, "计划产量(袋)": 10},
        {"产品": "乙", "产量(袋)": 420, "计划产量(袋)": 30}]
QUESTION = "请按整张表汇总两条记录的产量(袋)，总共多少袋？"


def _business_wire(wire):
    # An opaque cache key and random revision can contain the digits of a total.
    return re.sub(r'"cacheToken"\s*:\s*"[0-9a-f]{64}\.[0-9a-f]{32}"', '"cacheToken":"<opaque>"', wire)


async def _route(*args, **kwargs):
    answer, calls, wire = await _raw_route(*args, **kwargs)
    return answer, calls, _business_wire(wire)


def test_cache_revision_does_not_mask_totals_in_chunks_or_charts():
    token = 'a' * 64 + '.01420' + 'b' * 27
    meta = f'"cacheToken": "{token}"'
    assert '1420' not in _business_wire(meta)
    assert _business_wire('data: "1420"\n' + meta + ', "charts":[1420]').count('1420') == 2


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question,rows,total,unit", [
    (QUESTION, ROWS, "1,420", "袋"),
    (QUESTION.replace("两条", "二条"), ROWS, "1,420", "袋"),
    (QUESTION.replace("两条", "2条"), ROWS, "1,420", "袋"),
    (QUESTION.replace("两条", "2 条"), ROWS, "1,420", "袋"),
    (QUESTION.replace("两条", "十二条"), ROWS * 6, "8,520", "袋"),
    (QUESTION.replace("两条", "1,002条"), ROWS * 501, "711,420", "袋"),
    ("按全表汇总3条记录的重量（kg）,总共多少kg?", [{"重量(kg)": n} for n in (7, 16, 8)], "31", "kg"),
    ("按全表汇总产量(袋)，总共多少袋", ROWS, "1,420", "袋"),
])
async def test_exact_total(monkeypatch, stream, question, rows, total, unit):
    answer, calls, _ = await _route(monkeypatch, question, rows, whole_table_plan(next(k for k in rows[0] if "(" in k)),
                                    granted=True, stream=stream)
    assert total in answer and unit in answer, answer
    assert len(calls) == 1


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
                                    whole_table_plan("良品数(袋)"), granted=True, stream=stream)
    assert "1,420.00 袋" in answer, answer
    assert len(calls) == 1


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("row_units", [("箱", "箱"), ("袋", "箱")])
@pytest.mark.parametrize("field", [
    "良品数", "废品数", "件数", "批数", "良品数明细", "废品数明细", "包装件数明细", "生产批数明细",
    "pezzi", "PEZZI",
])
async def test_count_conflicting_units(monkeypatch, stream, row_units, field):
    from smartbi.api.chat import _rollup_retry_fields
    from smartbi.services.upload_daily_ask import upload_rollup_refusal

    rows = [{f"{field}(袋)": n, "单位": unit} for n, unit in zip((1000, 420), row_units)]
    question = QUESTION.replace("产量", field)
    answer, _, wire = await _route(monkeypatch, question, rows,
                                   {"intent": "none"}, granted=True, stream=stream)
    assert all("1,420" not in text and "1420" not in text for text in (answer, wire)), answer
    refusal = upload_rollup_refusal(question, "zh-CN")
    assert _rollup_retry_fields(refusal, question, pd.DataFrame(rows), [], "zh-CN") is None


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("field", ["废品数", "良品数明细", "废品数明细", "当天废品数明细", "pezzi", "PEZZI"])
async def test_scrap_count_matching_units(monkeypatch, stream, field):
    rows = [{f"{field}(袋)": n, "单位": "袋"} for n in (1000, 420)]
    answer, calls, _ = await _route(monkeypatch, QUESTION.replace("产量", field), rows,
                                    whole_table_plan(f"{field}(袋)"), granted=True, stream=stream)
    assert "1,420.00" in answer, answer
    assert len(calls) == 1


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("field", ["金额", "单价"])
async def test_restricted_column(monkeypatch, stream, field):
    rows = [{"产品": row["产品"], f"{field}(元)": row["产量(袋)"]} for row in ROWS]
    question = QUESTION.replace("产量", field).replace("袋", "元")
    if field == "金额":
        answer, _, _ = await _route(monkeypatch, question, rows, whole_table_plan("金额(元)"),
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
        events, done, prompts, calls = await post(monkeypatch, question, rows, cache=cache,
                                                  plans=[whole_table_plan("产量(袋)")])
        assert_complete(events, done)
        assert bool(done.get("cacheHit")) == hit
        if expected:
            assert expected in done["answer"] and not prompts
            assert len(calls) == (0 if hit else 1)
        else:
            assert "1,420" not in done["answer"]


def sum_plan(column):
    return {"intent": "compute", "publish": "exact", "group_by": [], "filters": [],
            "metrics": [{"name": column.split("(")[0], "func": "sum", "col": column}]}


def whole_table_plan(column):
    return {**sum_plan(column), "whole_table": True, "missing_dimensions": [], "unmet_conditions": []}


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    QUESTION,
    QUESTION.replace("汇总", "汇总一下"),
    QUESTION.replace("汇总", "汇总加一下"),
    QUESTION.replace("请", "请帮忙"),
    QUESTION.replace("总共", "加一下总共"),
    "麻烦按全表汇总一下产量(袋)，一共有多少袋？",
    "请问能否帮我按全表汇总一下两条记录的产量(袋)，一共有多少袋？",
    "按整张表来汇总产量(袋)",
    "请按全表来统计产量(袋)",
])
async def test_retry_scope_evidence(monkeypatch, stream, question):
    answer, calls, _ = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                    granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert all(key in calls[0] for key in ("whole_table", "missing_dimensions", "unmet_conditions"))
    assert "1,420.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    QUESTION.replace("两条", "三条"),
    QUESTION.replace("多少袋", "多少箱"),
    QUESTION.replace("总共", "按产品总共"),
    QUESTION.replace("两条", "1,002条"),
    QUESTION.replace("两条", "1，002条"),
    QUESTION.replace("两条", "1,02条"),
    "按全表汇总产量(袋)，分别有多少袋？",
    "按全表汇总产量(袋)，各自有多少袋？",
    QUESTION.replace("两条记录", "两条记录两条记录"),
    QUESTION.replace("两条记录", "第二条记录"),
    "按全表汇总产量(袋)，第 2 行，总共多少袋？",
    "按整张表来汇总三条记录的产量(袋)",
    "按整张表来汇总产量(袋)，总共多少箱？",
    "按整张表来汇总产量(袋)，每个车间有多少袋？",
    "按整张表来汇总产量(袋)，产品甲有多少袋？",
    "按车间汇总产量(袋)",
])
async def test_scope_claim_cannot_override_source(monkeypatch, stream, question):
    answer, _, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                   granted=True, stream=stream)
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
async def test_record_header_in_verified_count(monkeypatch, stream):
    rows = [{"记录": "甲", "产量(袋)": 3}, {"记录": "乙", "产量(袋)": 5}]
    answer, calls, _ = await _route(monkeypatch, QUESTION, rows, whole_table_plan("产量(袋)"),
                                    granted=True, stream=stream)
    assert len(calls) == 1 and "whole_table" in calls[0]
    assert "8.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("phrase", ["三条记录的", "第二条记录的", "两条记录的记录和"])
async def test_record_header_cannot_hide_conflicts(monkeypatch, stream, phrase):
    rows = [{**row, "记录": row["产品"]} for row in ROWS]
    question = QUESTION.replace("两条记录的", phrase)
    answer, _, wire = await _route(monkeypatch, question, rows, whole_table_plan("产量(袋)"),
                                   granted=True, stream=stream)
    assert "无法按" in answer and "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("classifier", ["条", "行", "份"])
async def test_short_record_count(monkeypatch, stream, classifier):
    for count in ("三", "3", "1 002", "两", "2"):
        question = f"按全表汇总产量(袋)，共{count}{classifier}，总共多少袋？"
        answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                           granted=True, stream=stream)
        if count in ("两", "2"):
            assert len(calls) == 1 and "1,420.00 袋" in answer
        else:
            assert "无法按" in answer and "1,420" not in wire and "1420" not in wire, answer
            assert not calls


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("count", ["1 002", "1\u202f002", "1, 002", "1 02"])
async def test_split_record_count_blocks_retry(monkeypatch, stream, count):
    from smartbi.api.chat import _rollup_retry_fields
    from smartbi.services.upload_daily_ask import upload_rollup_refusal

    question = QUESTION.replace("两条", count + "条")
    answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    assert "无法按" in answer and "1,420" not in wire and "1420" not in wire
    assert not calls
    refusal = upload_rollup_refusal(question, "zh-CN")
    assert _rollup_retry_fields(refusal, question, pd.DataFrame(ROWS), [], "zh-CN") is None


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("key,value", [
    ("whole_table", None), ("whole_table", "true"), ("whole_table", False),
    ("missing_dimensions", None), ("missing_dimensions", ["车间"]),
    ("unmet_conditions", None), ("unmet_conditions", ["夜班"]),
])
async def test_retry_incomplete_scope(monkeypatch, stream, key, value):
    plan = whole_table_plan("产量(袋)")
    if value is None:
        del plan[key]
    else:
        plan[key] = value
    answer, calls, wire = await _route(monkeypatch, QUESTION, ROWS, plan, granted=True, stream=stream)
    assert len(calls) == 1 and QUESTION in calls[0]
    assert "无法按" in answer and "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("field", ["产量", "件数", "批数", "入库量", "出库量", "良品数"])
@pytest.mark.parametrize("compute", [True, False])
@pytest.mark.parametrize("extra", [{}, {"单位": "袋"}])
async def test_planned_total(monkeypatch, stream, field, compute, extra):
    column = f"{field}(袋)"
    rows = [{column: n, **extra} for n in (1000, 420)]
    question = QUESTION.replace("产量", field)
    plan = whole_table_plan(column) if compute else {"intent": "none"}
    answer, calls, wire = await _route(monkeypatch, question, rows, plan, granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    if compute:
        assert "1,420.00 袋" in answer, answer
    else:
        assert "无法按" in answer and question in answer
        assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("field", ["入库量", "出库量"])
async def test_missing_inventory(monkeypatch, field):
    answer, calls, wire = await _route(monkeypatch, QUESTION.replace("产量", field), ROWS,
                                       whole_table_plan("产量(袋)"), granted=True, stream=True)
    assert not calls
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    QUESTION.replace("两条", "三条"),
    QUESTION.replace("多少袋", "多少箱"),
    QUESTION + "仅限甲",
    QUESTION.replace("两条", "十二条"),
    QUESTION.replace("两条", "一百零二条"),
    QUESTION.replace("两条", "十2条"),
    QUESTION.replace("总共", "总共分别"),
    QUESTION.replace("总共", "总共各自"),
    QUESTION.replace("汇总", "汇总分别"),
    QUESTION.replace("汇总", "汇总各自"),
    QUESTION.replace("总共", "那天总共"),
    QUESTION.replace("总共", "何时总共"),
    "按不存在的车间汇总产量(袋)",
    "按全表按车间汇总产量(袋)",
])
async def test_compute_cannot_override_scope(monkeypatch, stream, question):
    answer, _, wire = await _route(monkeypatch, question, ROWS, sum_plan("产量(袋)"),
                                   granted=True, stream=stream)
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("column,tail,expected", [
    ("计划产量(袋)", "", "40.00 袋"),
    ("产量(袋)", "，总共多少袋呢？", "1,420.00 袋"),
    ("计划产量(袋)", "，总共多少袋呢？", "40.00 袋"),
])
async def test_explicit_total_field(monkeypatch, stream, column, tail, expected):
    question = f"按全表汇总{column}{tail}"
    answer, calls, _ = await _route(monkeypatch, question, ROWS, whole_table_plan(column),
                                    granted=True, stream=stream)
    assert expected in answer, answer
    assert len(calls) == 1 and question in calls[0]


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    "按全表汇总产量(袋)和计划产量(袋)",
    "按全表汇总计划产量(袋)产量(袋)",
    "按全表汇总计划产量(袋)，总共多少箱呢？",
    "按全表汇总计划产量(袋)，总共多少袋子呢？",
])
async def test_ambiguous_total_or_wrong_unit(monkeypatch, stream, question):
    answer, _, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("计划产量(袋)"),
                                   granted=True, stream=stream)
    assert "40.00" not in answer and "1,420" not in wire


@pytest.mark.parametrize("stream", [False, True])
async def test_wrong_sum_column(monkeypatch, stream):
    answer, calls, _ = await _route(monkeypatch, QUESTION, ROWS, whole_table_plan("计划产量(袋)"),
                                     granted=True, stream=stream)
    assert len(calls) == 1 and QUESTION in calls[0]
    assert "40.00" not in answer and "1,420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("prefix", ["请帮我", "能否帮我", "麻烦您帮我们"])
async def test_whole_table_request_wording(monkeypatch, stream, prefix):
    question = f"{prefix}按全表汇总产量(袋)，总共多少袋？"
    answer, calls, _ = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                    granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "1,420.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("question", [
    "仅限甲，能否帮我按全表汇总产量(袋)，总共多少袋？",
    "麻烦您帮我们按全表汇总产量(袋)，按产品分别有多少袋？",
    "能否帮我按全表汇总三条记录的产量(袋)，总共多少袋？",
    "麻烦您帮我们按全表汇总产量(袋)，总共多少 箱？",
    "能否帮我按全表汇总产量(袋)，昨天有多少袋？",
])
async def test_rewording_cannot_hide_conflicts(monkeypatch, stream, question):
    answer, _, wire = await _route(monkeypatch, question, ROWS, sum_plan("产量(袋)"),
                                   granted=True, stream=stream)
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("prefix", [
    "按全表汇总产量(袋)", "请按整张表汇总两条记录的产量(袋)", "请帮忙按全表汇总产量(袋)",
])
@pytest.mark.parametrize("tail", [
    "总共有多少袋？", "一共有多少袋？", "有多少袋呢？", "总共有多少袋啊？", "总共有多少袋呀？",
])
async def test_quantity_question(monkeypatch, stream, prefix, tail):
    question = f"{prefix}，{tail}"
    answer, calls, _ = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                    granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0], (answer, len(calls))
    assert "1,420.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("operation", [
    "÷2", "/2", "×2", "*2", "+2", "-2", "除以二", "乘以两倍", "加二", "减二",
    "减半", "翻倍", "打八折", "乘以三", "再除以 ２", "的一半", "的三分之一",
    "，再翻番", "翻番", "，再折算", "，再取整",
    "，翻两番", "，两", "，兩", "，俩", "，仨", "，几番", "，若干", "，多退少补",
])
async def test_retry_cannot_ignore_arithmetic(monkeypatch, stream, operation):
    question = f"按全表汇总产量(袋){operation}，总共多少袋？"
    answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    assert len(calls) == 1 and "whole_table" in calls[0] and question in calls[0], operation
    assert "无法按" in answer and question.replace("*", r"\*") in answer, answer
    assert "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("constraint", [
    "不要合计", "不要算第一条", "别算第一条", "不含第一条", "排除第一条",
])
async def test_retry_cannot_ignore_negation(monkeypatch, stream, constraint):
    question = f"按全表汇总产量(袋)，{constraint}，总共有多少袋？"
    answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    if constraint in {"不要合计", "不要算第一条"}:
        assert len(calls) == 1 and "whole_table" in calls[0]
    assert "无法按" in answer and question in answer, answer
    assert "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("unit", ["箱啊", "袋子呀"])
async def test_retry_particle_cannot_mask_unit_conflict(monkeypatch, stream, unit):
    question = f"按全表汇总产量(袋)，总共有多少{unit}？"
    answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    assert not calls
    assert "无法按" in answer and "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("tail", [
    "不要合计，总共有多少袋", "分别有多少袋", "按车间汇总有多少袋", "那天有多少袋",
    "总共有多少箱", "总共有多少袋子", "仅限甲有多少袋", "三条记录有多少袋",
])
@pytest.mark.parametrize("prefix", ["", "请帮忙"])
async def test_quantity_scope_guard(monkeypatch, stream, tail, prefix):
    question = f"{prefix}按全表汇总产量(袋)，{tail}？"
    answer, _, wire = await _route(monkeypatch, question, ROWS, sum_plan("产量(袋)"),
                                   granted=True, stream=stream)
    assert "1,420" not in wire and "1420" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("prefix", ["能否帮我", "麻烦您帮我们"])
async def test_single_metric_scalar_scope(monkeypatch, stream, prefix):
    question = f"{prefix}按全表汇总产量(袋)，总共有多少袋？"
    rows = [{"产量(袋)": n} for n in (1000, 420)]
    answer, calls, _ = await _route(monkeypatch, question, rows, whole_table_plan("产量(袋)"),
                                    granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "1,420.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("qualifier", [
    "每个车间", "每条生产线", "每个班组", "每个仓库", "每种规格", "上半月", "夜班", "华东地区",
])
@pytest.mark.parametrize("make_plan", [sum_plan, whole_table_plan])
async def test_uncovered_scalar_scope(monkeypatch, stream, qualifier, make_plan):
    question = f"按全表汇总产量(袋)，{qualifier}有多少袋？"
    rows = [{"产量(袋)": n} for n in (1000, 420)]
    answer, calls, wire = await _route(monkeypatch, question, rows, make_plan("产量(袋)"),
                                       granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "无法按" in answer and question in answer, answer
    assert "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("grain", [
    "每行", "逐行", "分行", "各行", "每条", "每单", "每份", "每批", "每件", "每人",
    "每个", "每项", "各有", "单独", "各自", "每袋", "分别", "每一行", "逐个", "每日",
    "每组", "每列", "各条", "每箱", "",
])
async def test_retry_result_grain(monkeypatch, stream, grain):
    question = f"按全表汇总产量(袋)，{grain}有多少袋？"
    rows = [{"产量(袋)": n} for n in (1000, 420)]
    answer, calls, wire = await _route(monkeypatch, question, rows, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    # The count mismatch stops before planning, while daily QA replans once.
    assert len(calls) == {"每一行": 0, "每日": 2}.get(grain, 1)
    assert all(question in prompt for prompt in calls)
    if grain:
        if grain == "每日":
            assert ("无法按所问口径计算日级统计" if stream else "plan_invalid") in answer, answer
        else:
            assert "无法按" in answer and question in answer, answer
        assert "1,420" not in wire and "1420" not in wire
    else:
        assert "1,420.00 袋" in answer, answer


@pytest.mark.parametrize("stream", [False, True])
async def test_missing_group_after_total(monkeypatch, stream):
    question = QUESTION + "按车间分组"
    answer, calls, wire = await _route(monkeypatch, question, ROWS, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "无法按" in answer and question in answer, answer
    assert "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("plan", [{"intent": "none"}, whole_table_plan("计划产量(袋)")])
async def test_quantity_requires_matching_plan(monkeypatch, stream, plan):
    question = "按全表汇总产量(袋)，总共有多少袋？"
    answer, calls, wire = await _route(monkeypatch, question, ROWS, plan, granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "无法按" in answer and "1,420" not in wire and "40.00" not in answer


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("plan", [
    whole_table_plan("计划产量(袋)"), whole_table_plan("昨日产量(袋)"), whole_table_plan("总产量(袋)"), whole_table_plan("产量"),
    {**whole_table_plan("产量(袋)"), "filters": [{"col": "产品", "op": "eq", "value": "甲"}]},
    {**whole_table_plan("产量(袋)"), "group_by": ["产品"]},
    {**whole_table_plan("产量(袋)"), "intent": "none"},
    {**whole_table_plan("产量(袋)"), "window": {"col": "日期", "month": 2}},
    {**whole_table_plan("产量(袋)"), "unresolved_condition": "甲"},
    {**whole_table_plan("产量(袋)"), "metrics": whole_table_plan("产量(袋)")["metrics"] * 2},
])
async def test_retry_requires_exact_raw_sum(monkeypatch, stream, plan):
    rows = [{"产量(袋)": n} for n in (1000, 420)]
    question = "按全表汇总产量(袋)，总共有多少袋？"
    answer, calls, wire = await _route(monkeypatch, question, rows, plan, granted=True, stream=stream)
    assert len(calls) == 1 and question in calls[0]
    assert "无法按" in answer
    assert "1,420" not in wire and "1420" not in wire


@pytest.mark.parametrize("stream", [False, True])
@pytest.mark.parametrize("unit", ["袋", "箱"])
async def test_retry_exact_column_unit(monkeypatch, stream, unit):
    rows = [{"产量(袋)": n} for n in (1000, 420)]
    question = f"按全表汇总产量(袋)，总共有多少{unit}？"
    answer, calls, wire = await _route(monkeypatch, question, rows, whole_table_plan("产量(袋)"),
                                       granted=True, stream=stream)
    if unit == "袋":
        assert len(calls) == 1 and question in calls[0]
        assert "1,420.00 袋" in answer
    else:
        assert calls == []  # Unit conflicts are rejected before planning.
        assert "无法按" in answer
        assert "1,420" not in wire and "1420" not in wire
