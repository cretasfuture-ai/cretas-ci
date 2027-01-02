"""B287: 「每天总产量的最高值」 must answer like its EN/IT paraphrases (day totals, then the maximum)."""
import pytest

from smartbi.services.upload_daily_ask import daily_refusal
from tests.test_upload_daily_ask import assert_complete, number, post
from tests.test_upload_daily_planner import daily_plan

# Same-date rows must be summed first: 08-08 = 376.32, 08-09 = 416.10, 08-10 = 200.00.
ROWS = [
    {"日期": "2026-08-08", "产品名称": "A", "单位": "公斤", "产量": 120, "良品数": 4},
    {"日期": "2026-08-08", "产品名称": "B", "单位": "公斤", "产量": 116.1, "良品数": 4},
    {"日期": "2026-08-08", "产品名称": "C", "单位": "公斤", "产量": 140.22, "良品数": 4},
    {"日期": "2026-08-09", "产品名称": "A", "单位": "公斤", "产量": 130, "良品数": 4},
    {"日期": "2026-08-09", "产品名称": "B", "单位": "公斤", "产量": 150.1, "良品数": 4},
    {"日期": "2026-08-09", "产品名称": "C", "单位": "公斤", "产量": 136, "良品数": 4},
    {"日期": "2026-08-10", "产品名称": "A", "单位": "公斤", "产量": 200, "良品数": 4},
]
MAX_PLAN = daily_plan(stats=("max",))


@pytest.mark.parametrize("locale,question", [
    ("zh-CN", "每天总产量的最高值是多少？"),
    ("zh-CN", "每天总产量的最大值是多少？"),
    ("zh-CN", "每日总产量最高是多少？"),
    ("en-US", "What is the highest value of the total production per day?"),
    ("en-US", "What was the highest production day?"),
    ("it-IT", "Qual è il valore massimo della produzione totale al giorno?"),
    ("it-IT", "Qual è stato il giorno con la produzione più alta?"),
])
async def test_daily_total_maximum_answers_416_10(monkeypatch, locale, question):
    events, done, freeform, planner = await post(monkeypatch, question, ROWS, locale=locale, plans=[MAX_PLAN])
    assert_complete(events, done)
    assert planner and not freeform
    unit = "公斤" if locale == "zh-CN" else "kg"
    assert f"{number('416.10', locale)} {unit}" in done["answer"]
    assert "2026-08-09" in done["answer"]
    assert done["answer"] != daily_refusal(question, locale).text


@pytest.mark.parametrize("question", [
    "每天总产量的最高值是多少，只算A线？",
    "每天总产量的最高值是多少？只算产品A",
    "每天总产量的最高值乘以2是多少？",
])
async def test_uncovered_restriction_still_refused(monkeypatch, question):
    events, done, freeform, planner = await post(monkeypatch, question, ROWS, plans=[MAX_PLAN], answer="416.10")
    assert_complete(events, done)
    assert planner and not freeform and not done["charts"] and not done.get("blocks")
    assert done["answer"] == daily_refusal(question, "zh-CN").text


async def test_missing_metric_is_not_invented(monkeypatch):
    question = "每天总蒸汽压力的最高值是多少？"
    events, done, freeform, planner = await post(
        monkeypatch, question, ROWS, plans=[daily_plan("蒸汽压力", stats=("max",))], answer="416.10",
    )
    assert_complete(events, done)
    assert "416.10" not in done["answer"] and not done["charts"]


OCTOBER_ROWS = [
    {"日期": "2026-10-03", "产品名称": "A", "单位": "公斤", "产量": 120},
    {"日期": "2026-10-03", "产品名称": "B", "单位": "公斤", "产量": 80},
    {"日期": "2026-10-04", "产品名称": "A", "单位": "公斤", "产量": 150},
    {"日期": "2026-10-05", "产品名称": "A", "单位": "公斤", "产量": 50},
]


@pytest.mark.parametrize("question", [
    "Quale giorno ha avuto il massimo della produzione a ottobre?",
    "Quale giorno di ottobre ha avuto la produzione più alta?",
    "In quale giorno di ottobre la produzione è stata più alta?",
])
async def test_italian_october_daily_max_sums_same_date_rows(monkeypatch, question):
    events, done, freeform, planner = await post(
        monkeypatch, question, OCTOBER_ROWS, locale="it-IT", plans=[MAX_PLAN],
    )
    assert_complete(events, done)
    assert planner and not freeform
    assert "200,00 kg" in done["answer"]
    assert "2026-10-03" in done["answer"]


async def test_italian_october_max_respects_month_boundaries_and_declared_unit(monkeypatch):
    rows = [
        {"Date": "2026-09-30", "Production (kg)": 999},
        {"Date": "2026-10-01", "Production (kg)": 40},
        {"Date": "2026-10-01", "Production (kg)": 70},
        {"Date": "2026-10-31", "Production (kg)": 80},
        {"Date": "2026-11-01", "Production (kg)": 999},
    ]
    question = "Quale giorno di ottobre ha avuto la produzione più alta?"
    plan = daily_plan("Production (kg)", stats=("max",))
    events, done, freeform, planner = await post(
        monkeypatch, question, rows, locale="it-IT", plans=[plan],
        field_overrides={"Date": ("Date", False, True, True)},
    )
    assert_complete(events, done)
    assert planner and not freeform
    assert "110,00 kg" in done["answer"]
    assert "2026-10-01" in done["answer"]
    assert "999,00" not in done["answer"]
