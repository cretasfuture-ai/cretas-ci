"""B476: structured Blacklake metric API (Java unified AI entry -> Python), through the real auth middleware."""
from datetime import date, datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock

import pytest
from fastapi import FastAPI
from httpx import ASGITransport, AsyncClient

from auth_middleware import JWTAuthMiddleware
from smartbi.api import blacklake_metric as api
from smartbi.services import external_production
from smartbi.services.external_production import ExternalProduction
from . import blacklake_ask, blacklake_yield

FACTORY = "LIUSHANMEN"
SECRET = "test-internal-secret-b476"
URL = api.PREFIX + "/query"
WEEK = {"startDate": "2026-11-16", "endDate": "2026-11-22"}
COLLECTED = datetime(2026, 11, 26, 0, 1, tzinfo=timezone.utc)

# Production shape of the 2026-11-16..22 window: the only non-zero defects are 砍排修油 363 + 160 KG;
# finished goods receipt (成品入库) has 9473.73 KG good and 0 defects.
METRIC_REPORTS = [
    (16, "P1", "嫩滑牛肉片", "砍排修油", "KG", "1200.00", "363"),
    (17, "P1", "嫩滑牛肉片", "砍排修油", "KG", "800.00", "160"),
    (16, "P1", "嫩滑牛肉片", "切配", "KG", "950.00", "0"),
    (16, "P1", "嫩滑牛肉片", "成品入库", "KG", "6357.33", "0"),
    (17, "P2", "黑椒牛柳", "成品入库", "KG", "3116.40", "0"),
    (25, "P1", "嫩滑牛肉片", "砍排修油", "KG", "10", "999"),  # outside the window
]


def _rows():
    return [{"report_date": date(2026, 11, day), "product_code": code, "product_name": name, "process_name": stage,
             "unit": unit, "good_qty": Decimal(good), "defect_qty": Decimal(defect)}
            for day, code, name, stage, unit, good, defect in METRIC_REPORTS]


@pytest.fixture
def metric_app(monkeypatch):
    monkeypatch.setenv("INTERNAL_API_SECRET", SECRET)
    rows = _rows()

    async def load(factory_id, start, end, *, summary_only=False, configured_source=False):
        assert factory_id == FACTORY and configured_source
        return ExternalProduction(COLLECTED, [r for r in rows if start <= r["report_date"] <= end])

    configured = AsyncMock(return_value=True)
    monkeypatch.setattr(external_production, "has_configured_blacklake", configured)
    monkeypatch.setattr(external_production, "load_external_production", AsyncMock(side_effect=load))
    monkeypatch.setattr(ExternalProduction, "stale", property(lambda _: False))

    def no_sentence_reading(_question):
        raise AssertionError("structured metric path must not read the question")

    monkeypatch.setattr(blacklake_ask, "recognize", no_sentence_reading)
    app = FastAPI()
    app.include_router(api.router)
    return JWTAuthMiddleware(app, jwt_secret="unused-jwt-secret"), configured


def _headers(role="factory_super_admin", factory=FACTORY, secret=SECRET, locale=None):
    headers = {"X-Factory-Id": factory, "X-User-Role": role, "X-User-Id": "1309"}
    if locale:
        headers["Accept-Language"] = locale
    if secret:
        headers["X-Internal-Secret"] = secret
    return headers


async def _post(app, body, **header_args):
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        return await client.post(URL, json={"factoryId": FACTORY, **body}, headers=_headers(**header_args))


@pytest.mark.asyncio
async def test_defects_default_to_all_stages_and_list_only_non_zero(metric_app):
    app, _ = metric_app
    resp = await _post(app, {"metric": "defects", **WEEK})
    assert resp.status_code == 200, resp.text
    data = resp.json()["data"]
    text = data["answer"]
    assert data["status"] == "answered" and data["scope"] == "all_stages" and data["source"] == "blacklake"
    assert "砍排修油 523.00 KG" in text, text
    assert "1 项有不良" in text and "其余 2 项为 0" in text, text
    # Zero-value stages are counted, never listed as readings (the online symptom listed 成品入库 0KG).
    assert "成品入库 0" not in text and "切配" not in text and "0KG" not in text and "0%" not in text
    assert "999" not in text  # Rows outside the window are not read.
    assert "来源：黑湖" in text and data["collectedAt"].startswith("2026-11-26")


@pytest.mark.asyncio
async def test_metric_answer_includes_coverage_warning(metric_app, monkeypatch):
    from . import blacklake_gaps
    monkeypatch.setattr(blacklake_gaps, 'coverage_notice', AsyncMock(return_value=' 数据缺口：11-21、11-22 没有报工。'))
    app, _ = metric_app
    data = (await _post(app, {"metric": "good", **WEEK})).json()['data']
    assert '11-21、11-22 没有报工' in data['answer']


@pytest.mark.asyncio
async def test_finished_scope_defects_say_zero_without_inventing_stage_numbers(metric_app):
    app, _ = metric_app
    data = (await _post(app, {"metric": "defects", "scope": "finished", **WEEK})).json()["data"]
    assert data["scope"] == "finished"
    assert "成品入库每日不良数量全部为 0" in data["answer"] and "523" not in data["answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize("metric", ["good", "finished_receipt"])
async def test_receipt_summary_uses_one_separator_after_dates(metric_app, monkeypatch, metric):
    from . import blacklake_metric

    app, _ = metric_app
    monkeypatch.setattr(external_production, "load_external_production",
                        AsyncMock(return_value=ExternalProduction(COLLECTED, [])))
    receipts = AsyncMock(return_value=[
        {"unit": "盒", "quantity": 20, "snapshot_collected_at": COLLECTED},
        {"unit": "KG", "quantity": "4.5", "snapshot_collected_at": COLLECTED},
    ])
    monkeypatch.setattr(blacklake_metric.ops_store, "load_finished_receipts", receipts)
    data = (await _post(app, {"metric": metric, **WEEK})).json()["data"]
    receipts.assert_awaited_once_with(FACTORY, date(2026, 11, 16), date(2026, 11, 22))
    assert data["answer"].startswith("2026-11-16 至 2026-11-22：成品入库共 2 行")
    assert "盒 20；KG 4.5" in data["answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize("locale, expected", [
    ("it-IT", "512 confezioni; 1903 scatole; 314 sacchetti"),
    ("en-US", "512 packs; 1903 boxes; 314 bags"),
    ("zh-CN", "512 包；1903 盒；314 袋"),
])
async def test_good_summary_localizes_only_display_units(metric_app, monkeypatch, locale, expected):
    app, _ = metric_app
    rows = [dict(_rows()[3], unit=unit, good_qty=Decimal(qty)) for unit, qty in
            [("KG", "52711.827"), ("包", "512"), ("盒", "1903"), ("袋", "314")]]
    monkeypatch.setattr(external_production, "load_external_production",
                        AsyncMock(return_value=ExternalProduction(COLLECTED, rows)))
    answer = (await _post(app, {"metric": "good", **WEEK}, locale=locale)).json()["data"]["answer"]
    assert "52711.827 KG" in answer and expected in answer
    if locale != "zh-CN":
        assert not any(unit in answer for unit in ("包", "盒", "袋"))


@pytest.mark.asyncio
async def test_good_quantity_is_the_finished_goods_receipt_total(metric_app):
    app, _ = metric_app
    data = (await _post(app, {"metric": "good", **WEEK})).json()["data"]
    # Same wording and number as the factory-analysis ask entry (RETEST-CAR8: 9473.73 KG for this window).
    assert data["answer"].startswith("2026-11-16 至 2026-11-22：成品入库良品量：9473.73 KG。"), data["answer"]
    staged = (await _post(app, {"metric": "good", "scope": "all_stages", **WEEK})).json()["data"]["answer"]
    assert "按工序分别统计良品量" in staged and "砍排修油 2000 KG" in staged, staged


@pytest.mark.asyncio
async def test_finished_defect_rate_is_the_whole_period_rate(metric_app):
    app, _ = metric_app
    data = (await _post(app, {"metric": "defect_rate", **WEEK})).json()["data"]
    assert "成品入库总体不良率" in data["answer"] and "按 KG 计为 0%" in data["answer"], data["answer"]


@pytest.mark.asyncio
async def test_yield_uses_the_cost_page_reading(metric_app, monkeypatch):
    app, _ = metric_app
    payload = {"summary": {"workOrderCount": 58, "yieldComparableOrders": 22, "yieldRate": Decimal("98.70336")},
               "workOrders": [{"productCode": "P1", "yieldUnavailableReason": "incompatible_units"}] * 27
               + [{"productCode": "P1", "yieldUnavailableReason": "missing_issue"}] * 9,
               "products": [], "stale": False, "costCollectedAt": COLLECTED, "issueCollectedAt": COLLECTED}
    read = AsyncMock(return_value=payload)
    monkeypatch.setattr(blacklake_yield, "read", read)
    data = (await _post(app, {"metric": "yield", "startDate": "2026-10-01", "endDate": "2026-10-31"})).json()["data"]
    assert "全厂出成率为 98.7%，按 22 张可比工单计算（共 58 张工单）" in data["answer"], data["answer"]
    assert read.await_args.args[1:] == (FACTORY, date(2026, 10, 1), date(2026, 10, 31))
    assert read.await_args.kwargs == {"configured_source": True}


@pytest.mark.asyncio
async def test_yield_permission_denial_has_no_number(metric_app, monkeypatch):
    app, _ = metric_app
    monkeypatch.setattr(blacklake_yield, "read", AsyncMock(return_value=blacklake_yield.Denied("role")))
    data = (await _post(app, {"metric": "yield", **WEEK})).json()["data"]
    assert data["status"] == "denied" and "%" not in data["answer"]


@pytest.mark.asyncio
async def test_empty_window_is_no_data_not_zero(metric_app):
    app, _ = metric_app
    data = (await _post(app, {"metric": "defects", "startDate": "2026-09-01", "endDate": "2026-09-07"})).json()["data"]
    assert data["status"] == "no_data" and "黑湖没有可用于回答本问题的报工数据" in data["answer"]
    assert "为 0" not in data["answer"]


@pytest.mark.asyncio
@pytest.mark.parametrize(("header_args", "status"), [
    ({"secret": None}, 401),                 # user token / no secret never reaches it
    ({"secret": "wrong"}, 401),
    ({"factory": "F006"}, 403),              # X-Factory-Id must be the body factory
    ({"role": "operator"}, 403),             # same analytics role gate as the ask entry
])
async def test_internal_identity_is_required(metric_app, header_args, status):
    app, _ = metric_app
    resp = await _post(app, {"metric": "defects", **WEEK}, **header_args)
    assert resp.status_code == status, resp.text
    assert resp.json()["success"] is False and "answer" not in resp.text


@pytest.mark.asyncio
async def test_unconfigured_factory_and_read_failure_are_errors_not_zero(metric_app, monkeypatch):
    app, configured = metric_app
    configured.return_value = False
    resp = await _post(app, {"metric": "good", **WEEK})
    assert resp.status_code == 409 and resp.json()["code"] == "NOT_CONFIGURED"
    configured.return_value = True
    monkeypatch.setattr(external_production, "load_external_production", AsyncMock(side_effect=RuntimeError("db")))
    resp = await _post(app, {"metric": "good", **WEEK})
    assert resp.status_code == 503 and resp.json()["success"] is False and resp.json()["code"] == "SOURCE_UNAVAILABLE"


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"metric": "sales", **WEEK},
    {"metric": "defects", "scope": "line", **WEEK},
    {"metric": "defects", "startDate": "2026-11-22", "endDate": "2026-11-16"},
    {"metric": "defects", "question": "上周不良有哪些", **WEEK},  # no free text accepted
])
async def test_only_structured_parameters_are_accepted(metric_app, body):
    app, _ = metric_app
    resp = await _post(app, body)
    assert resp.status_code == 422, resp.text


@pytest.mark.parametrize("payload", [None, {}, {"summary": None}])
def test_yield_dataset_for_empty_period_is_no_candidate_not_an_error(payload):
    # 12-12 live: 「上周产量」 on an empty week logged TypeError from dataset_for (summary None).
    assert blacklake_yield.dataset_for(payload, None, date(2026, 12, 6)) is None


@pytest.mark.parametrize("locale, question, expected_parts", [
    ("it-IT", "Qual è stato il giorno con la produzione più alta a novembre 2026?",
     ["Giorno con la produzione più alta", "2026-11-05 (150 kg)", "2026-11-03, 2026-11-04 (20 scatole)"]),
    ("en-US", "What was the highest production day in November 2026?",
     ["Highest daily finished goods receipt:", "2026-11-05 (150 kg)", "2026-11-03, 2026-11-04 (20 boxes)"]),
    ("zh-CN", "2026年11月哪一天产量最高？",
     ["成品入库良品量日最高：", "2026-11-05 (150 KG)", "2026-11-03、2026-11-04 (20 盒)"]),
])
def test_configured_blacklake_peak_day_separates_units_and_handles_ties(locale, question, expected_parts):
    import re
    from . import configured_blacklake_ask

    sample_rows = [
        {"report_date": date(2026, 11, 3), "product_code": "P1", "product_name": "A",
         "process_name": "成品入库", "unit": "KG", "good_qty": Decimal("80"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 5), "product_code": "P1", "product_name": "A",
         "process_name": "成品入库", "unit": "KG", "good_qty": Decimal("100"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 5), "product_code": "P2", "product_name": "B",
         "process_name": "成品入库", "unit": "KG", "good_qty": Decimal("50"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 3), "product_code": "P3", "product_name": "C",
         "process_name": "成品入库", "unit": "盒", "good_qty": Decimal("20"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 4), "product_code": "P3", "product_name": "C",
         "process_name": "成品入库", "unit": "盒", "good_qty": Decimal("20"), "defect_qty": Decimal("0")},
    ]
    tr = lambda zh, en, it: zh if locale == "zh-CN" else en if locale == "en-US" else it
    assert configured_blacklake_ask._production_fallback(question) == "production"
    ans = configured_blacklake_ask._production_answer(sample_rows, question, tr, locale=locale)
    assert ans is not None
    for part in expected_parts:
        assert part in ans, ans
    if locale != "zh-CN":
        assert not re.search(r"[\u4e00-\u9fff]", ans), ans

    # Non-peak monthly total question keeps the existing total behavior.
    total_q = "2026年11月产量多少" if locale == "zh-CN" else (
        "What was the production in November 2026?" if locale == "en-US"
        else "Qual è stata la produzione a novembre 2026?"
    )
    total_ans = configured_blacklake_ask._production_answer(sample_rows, total_q, tr, locale=locale)
    assert "230" in total_ans and "40" in total_ans, total_ans


@pytest.mark.asyncio
async def test_configured_blacklake_answer_handles_peak_day_when_decided_and_calendar_unsupported(monkeypatch):
    import re
    from types import SimpleNamespace
    from . import configured_blacklake_ask, configured_source, conversation

    sample_rows = [
        {"report_date": date(2026, 11, 3), "product_code": "P1", "product_name": "A",
         "process_name": "成品入库", "unit": "KG", "good_qty": Decimal("80"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 5), "product_code": "P1", "product_name": "A",
         "process_name": "成品入库", "unit": "KG", "good_qty": Decimal("150"), "defect_qty": Decimal("0")},
        {"report_date": date(2026, 11, 4), "product_code": "P3", "product_name": "C",
         "process_name": "成品入库", "unit": "盒", "good_qty": Decimal("20"), "defect_qty": Decimal("0")},
    ]
    monkeypatch.setattr(configured_source, "is_blacklake", AsyncMock(return_value=True))
    monkeypatch.setattr(external_production, "load_external_production",
                        AsyncMock(return_value=ExternalProduction(COLLECTED, sample_rows)))
    monkeypatch.setattr(ExternalProduction, "stale", property(lambda _: False))
    monkeypatch.setattr(configured_blacklake_ask.blacklake_gaps, "coverage_notice", AsyncMock(return_value=""))

    def make_req(q):
        return SimpleNamespace(question=q, period_type=None, year=None, start_month=None, end_month=None,
                               analysis_subject=None, point_focus=None)

    def make_http(locale):
        return SimpleNamespace(state=SimpleNamespace(role="factory_super_admin", locale=locale),
                               headers={"Accept-Language": locale})

    base_scope = {"year": 2026, "period_type": "all", "start_month": 1, "end_month": 12}

    # 1. decided=True for IT and EN peak-day questions must NOT fall through to generic planner.
    monkeypatch.setattr(
        conversation, "plan",
        AsyncMock(return_value=([], {"mode": "ai", "periods": [{"start": "2026-11-01", "end": "2026-11-30", "label": "2026-11"}]})),
    )
    for locale, q, expected in [
        ("it-IT", "Qual è stato il giorno con la produzione più alta a novembre 2026?", ["2026-11-05 (150 kg)", "2026-11-04 (20 scatole)"]),
        ("en-US", "What was the highest production day in November 2026?", ["2026-11-05 (150 kg)", "2026-11-04 (20 boxes)"]),
    ]:
        out = await configured_blacklake_ask.answer(make_req(q), make_http(locale), FACTORY, dict(base_scope), "business")
        assert out is not None and out.status == "answered", out
        for part in expected:
            assert part in out.text, out.text
        assert not re.search(r"[\u4e00-\u9fff]", out.text), out.text

    # 2. Planner falsely marking calendar period "2026年11月" as unsupported filter must recover cleanly.
    monkeypatch.setattr(
        conversation, "plan",
        AsyncMock(return_value=([], {"mode": "ai", "unsupported": "filter", "unsupportedFilter": "2026年11月"})),
    )
    zh_out = await configured_blacklake_ask.answer(
        make_req("2026年11月哪一天产量最高？"), make_http("zh-CN"), FACTORY, dict(base_scope), "business"
    )
    assert zh_out is not None and zh_out.status == "answered", zh_out
    assert "2026-11-05 (150 KG)" in zh_out.text and "2026-11-04 (20 盒)" in zh_out.text, zh_out.text


