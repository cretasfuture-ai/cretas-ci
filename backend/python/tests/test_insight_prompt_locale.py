"""Inspect the actual insight request without contacting the KB or a model."""
import asyncio
from unittest.mock import AsyncMock, Mock

import pandas as pd
import pytest

from smartbi.services.insights import generator


EXPECTED_LABELS = {
    "zh-CN": ("[毛]", "[净]", "[按营业额]", "[按订单数]", "[按笔数]", "未含成本", "推断分类"),
    "en-US": ("[gross]", "[net]", "[by revenue]", "[by order count]", "[by transaction count]",
              "costs excluded", "inferred classification"),
    "it-IT": ("[lordo]", "[netto]", "[per fatturato]", "[per numero di ordini]",
              "[per numero di transazioni]", "costi esclusi", "classificazione dedotta"),
}


@pytest.mark.parametrize("rows", [10, 50, 200])
@pytest.mark.parametrize("locale,language", [
    ("zh-CN", "中文"), ("it-IT", "Italian"), ("en-US", "English"),
])
def test_insight_prompt_language(monkeypatch, rows, locale, language):
    call = AsyncMock(return_value="")
    monkeypatch.setattr(generator.llm, "call_llm", call)
    monkeypatch.setattr(generator.sc, "get_food_kb_context_with_timeout", AsyncMock(return_value=""))
    service = object.__new__(generator.InsightGenerator)
    service.model_override = None
    frame = pd.DataFrame({"quantity": range(rows)})
    asyncio.run(service._generate_llm_insights(frame, [], [], None, locale=locale))
    call.assert_awaited_once()
    system = call.await_args.args[1]
    assert "数字引用铁律" in system and "executive_summary" in system
    labeling = next(line for line in system.splitlines() if "C-rec 7" in line)
    assert "has_cost_data=false" in labeling and "inferred=true" in labeling
    for label in EXPECTED_LABELS[locale]:
        assert label in labeling
    if locale == "en-US":
        assert "不用英文术语或英文缩写" not in system
        assert "Use plain English and avoid unexplained jargon or abbreviations." in system
    else:
        assert "不用英文术语或英文缩写" in system
    if locale == "zh-CN":
        assert "翻译为中文" in system
        assert "Write all user-visible prose" not in system
    else:
        for label in EXPECTED_LABELS["zh-CN"]:
            assert label not in system
        assert f"Write all user-visible prose in {language} ({locale})" in system
        assert "翻译为中文" not in system
        assert "使用中文" not in system
        assert "{language_rule}" not in system
        assert "列名和月份名称均使用指定的输出语言" in system


def _generate_with_failure(monkeypatch, error, **kwargs):
    frame = Mock(side_effect=error)
    monkeypatch.setattr(generator, "_conclusion_frame", frame)
    service = object.__new__(generator.InsightGenerator)
    service.model_override = "offline"
    data = [{"quantity": 1}]
    result = asyncio.run(service.generate_insights(data, **kwargs))
    frame.assert_called_once_with(data)
    return result


@pytest.mark.parametrize("kwargs,message", [
    ({}, "分析生成失败，请稍后重试"),
    ({"locale": "zh-CN"}, "分析生成失败，请稍后重试"),
    ({"locale": "en-US"}, "Failed to generate insights. Please try again later."),
    ({"locale": "it-IT"}, "Impossibile generare l’analisi. Riprova più tardi."),
])
def test_insight_failure_locale(monkeypatch, kwargs, message):
    result = _generate_with_failure(monkeypatch, RuntimeError("private detail"), **kwargs)
    assert result == {"success": False, "error": message, "insights": [], "cacheHit": False}


def test_insight_special_failures(monkeypatch):
    busy = generator.LocalModelBusy("insights", [])
    refused = generator.EgressRedactionError("private detail")
    for error, fields in [
        (busy, {"error": str(busy), "message": str(busy), "reason": busy.reason}),
        (refused, {"error": generator.egress_refusal_message(refused)}),
        (generator.AnswerLanguageError(), {"error": generator.MESSAGES["it-IT"]["unavailable"]}),
    ]:
        result = _generate_with_failure(monkeypatch, error, locale="it-IT")
        assert result == {"success": False, "insights": [], "cacheHit": False, **fields}


def _generate_display_fields(insight, **kwargs):
    service = object.__new__(generator.InsightGenerator)
    service.model_override = "offline"
    service.settings = Mock(llm_api_key="offline")
    service._generate_llm_insights = AsyncMock(return_value=[insight])
    result = asyncio.run(service.generate_insights(
        [{"quantity": 1, "store": "春风门店"}], max_insights=1, **kwargs,
    ))
    service._generate_llm_insights.assert_awaited_once()
    return result


@pytest.mark.parametrize("locale,body", [
    ("en-US", "Sales increased significantly this quarter."),
    ("it-IT", "Le vendite sono aumentate nel trimestre."),
])
@pytest.mark.parametrize("fields", [
    {"title": "销售增长明显"},
    {"metric": "销售金额"},
    {"dimension": "销售区域"},
    {"action_items": ["春风门店", "检查库存"]},
    {"risk_alerts": [{"severity": "high", "mitigation": "增加库存"}]},
    {"risk_alerts": [{"description": "库存不足"}]},
    {"opportunities": [{"title": "扩大销售"}]},
    {"opportunities": [{"potential_impact": "提高收益"}]},
    {"opportunities": [{"action_required": "补充库存"}]},
    {"sensitivity_analysis": [{"factor": "销售价格"}]},
    {"sensitivity_analysis": [{"current_value": "每箱十元"}]},
    {"sensitivity_analysis": [{"impact_description": "收入减少"}]},
])
def test_mixed_insight_language(locale, body, fields):
    result = _generate_display_fields({"source": "llm", "text": body, **fields}, locale=locale)
    assert result == {"success": False, "error": generator.MESSAGES[locale]["unavailable"],
                      "insights": [], "cacheHit": False}


@pytest.mark.parametrize("locale,body,local_title,foreign_title,foreign_trend", [
    ("en-US", "Revenue increased this quarter.", "Sales growth", "Vendite record", "Vendite in crescita"),
    ("it-IT", "Il fatturato è aumentato.", "Vendite record", "Sales growth", "Sales in growth"),
])
@pytest.mark.parametrize("case", ["local", "foreign", "trend", "code", "quantity", "name", "neutral"])
def test_insight_title_language(locale, body, local_title, foreign_title, foreign_trend, case):
    title = {"local": local_title, "foreign": foreign_title, "trend": foreign_trend,
             "code": "SKU-42", "quantity": "10 kg", "name": "春风门店", "neutral": "KPI Q4"}[case]
    insight = {"source": "llm", "text": body, "title": title}
    result = _generate_display_fields(insight, locale=locale)
    if case in {"foreign", "trend"}:
        assert result == {"success": False, "error": generator.MESSAGES[locale]["unavailable"],
                          "insights": [], "cacheHit": False}
    else:
        assert result["success"] is True
        assert result["insights"] == [insight]


_MODIFIED_TREND_TITLES = [
    "Vendite in forte crescita del 10%", "Ricavi in forte calo del 0.25%",
    "Vendite in lieve calo", "Ricavi IN LIEVE CRESCITA",
    "Vendite in lieve calo del 10,5%", "Ricavi in lieve crescita del 2%",
]


@pytest.mark.parametrize("title", [
    "Vendite in forte crescita", "Ricavi IN FORTE CRESCITA", "Vendite in forte calo",
    *_MODIFIED_TREND_TITLES,
])
def test_italian_modified_trend_title(title):
    insight = {"source": "llm", "text": "Il fatturato è aumentato.", "title": title}
    assert _generate_display_fields(insight, locale="it-IT") == {
        "success": True, "insights": [insight], "totalGenerated": 1, "method": "llm", "cacheHit": False,
    }


@pytest.mark.parametrize("section", [None, "risk_alerts", "opportunities"])
@pytest.mark.parametrize("title", ["Vendite in forte crescita", *_MODIFIED_TREND_TITLES])
@pytest.mark.parametrize("locale,body", [
    ("it-IT", "Il fatturato è aumentato."),
    ("en-US", "Revenue increased this quarter."),
])
@pytest.mark.parametrize("entry", ["validate", "generate"])
def test_trend_title_language_by_section(section, title, locale, body, entry):
    fields = {"title": title} if section is None else {section: [{"title": title}]}
    if entry == "validate":
        if locale == "it-IT":
            generator._check_display_language(fields, locale, [])
        else:
            with pytest.raises(generator.AnswerLanguageError):
                generator._check_display_language(fields, locale, [])
        return

    insight = {"source": "llm", "text": body, **fields}
    result = _generate_display_fields(insight, locale=locale)
    if locale == "it-IT":
        assert result["success"] is True
        assert result["insights"] == [insight]
    else:
        assert result == {"success": False, "error": generator.MESSAGES[locale]["unavailable"],
                          "insights": [], "cacheHit": False}


@pytest.mark.parametrize("section", ["risk_alerts", "opportunities"])
@pytest.mark.parametrize("key,value", [
    ("title", "Vendite in forte crescita del 10%%"),
    ("title", "Vendite in forte crescita this quarter"),
    ("description", "Vendite in forte crescita"),
])
def test_nested_trend_title_limits(section, key, value):
    fields = {section: [{key: value}]}
    with pytest.raises(generator.AnswerLanguageError):
        generator._check_display_language(fields, "it-IT", [])
    insight = {"source": "llm", "text": "Il fatturato è aumentato.", **fields}
    assert _generate_display_fields(insight, locale="it-IT") == {
        "success": False, "error": generator.MESSAGES["it-IT"]["unavailable"],
        "insights": [], "cacheHit": False,
    }


@pytest.mark.parametrize("section,key,phrase", [
    ("risk_alerts", "mitigation", "Controllare scorte"),
    ("risk_alerts", "mitigation", "«Controllare scorte!»"),
    ("opportunities", "action_required", "Controllare scorte"),
    ("risk_alerts", "title", "Vendite record"),
    ("opportunities", "title", "Vendite record"),
])
def test_nested_insight_phrase_language(section, key, phrase):
    fields = {section: [{key: phrase}]}
    generator._check_display_language(fields, "it-IT", [])
    with pytest.raises(generator.AnswerLanguageError):
        generator._check_display_language(fields, "en-US", [])
    insight = {"source": "llm", "text": "Revenue increased this quarter.", **fields}
    assert _generate_display_fields(insight, locale="en-US") == {
        "success": False, "error": generator.MESSAGES["en-US"]["unavailable"],
        "insights": [], "cacheHit": False,
    }


@pytest.mark.parametrize("locale,body,local,foreign", [
    ("en-US", "Revenue increased this quarter.", "Sales growth", "Vendite record"),
    ("it-IT", "Il fatturato è aumentato.", "Vendite record", "Sales growth"),
])
@pytest.mark.parametrize("section", ["risk_alerts", "opportunities"])
def test_description_language(section, locale, body, local, foreign):
    insight = {"source": "llm", "text": body, section: [{"description": local}]}
    result = _generate_display_fields(insight, locale=locale)
    assert result["success"] is True
    assert result["insights"] == [insight]
    for phrase in (foreign, f"«{foreign}!»"):
        mixed = {**insight, section: [{"description": phrase}]}
        assert _generate_display_fields(mixed, locale=locale) == {
            "success": False, "error": generator.MESSAGES[locale]["unavailable"],
            "insights": [], "cacheHit": False,
        }


@pytest.mark.parametrize("section", ["risk_alerts", "opportunities"])
def test_description_phrase_scope(section):
    fields = {
        section: [{"description": label, "severity": "high"} for label in
                  ("Scorte", "SKU-42 scorte", "10% scorte", "春风门店 scorte")],
    }
    generator._check_display_language(fields, "en-US", ["春风门店"])


@pytest.mark.parametrize("section,field", [
    ("opportunities", "potential_impact"),
    ("sensitivity_analysis", "impact_description"),
])
def test_italian_impact_language(section, field):
    insight = {"source": "llm", "text": "Il fatturato è aumentato."}
    for label in ("Vendite record 10%", "+10%", "SKU-42", "春风门店"):
        local = {**insight, section: [{field: label}]}
        result = _generate_display_fields(local, locale="it-IT")
        assert result["success"] is True
        assert result["insights"] == [local]

    mixed = {**insight, section: [{field: "Sales growth 10%"}]}
    assert _generate_display_fields(mixed, locale="it-IT") == {
        "success": False, "error": generator.MESSAGES["it-IT"]["unavailable"],
        "insights": [], "cacheHit": False,
    }


def test_mitigation_language_preserves_neutral_labels():
    fields = {"risk_alerts": [{"mitigation": "Check inventory"}]}
    generator._check_display_language(fields, "en-US", [])
    with pytest.raises(generator.AnswerLanguageError):
        generator._check_display_language(fields, "it-IT", [])
    for label in ("Scorte", "SKU-42 scorte", "10% scorte", "春风门店 scorte"):
        generator._check_display_language(
            {"risk_alerts": [{"mitigation": label, "severity": "high"}]}, "en-US", ["春风门店"]
        )


@pytest.mark.parametrize("action", [
    "Controllare le scorte", "Ridurre subito gli sprechi", "Controllare scorte",
    *(f"Controllare scorte{mark}" for mark in ".!?…:"),
    "«Controllare scorte!»",
])
def test_english_insight_rejects_italian_action(action):
    insight = {"source": "llm", "text": "Revenue increased this quarter.",
               "action_items": ["Check the inventory", action]}
    result = _generate_display_fields(insight, locale="en-US")
    assert result == {"success": False, "error": generator.MESSAGES["en-US"]["unavailable"],
                      "insights": [], "cacheHit": False}


@pytest.mark.parametrize("title", [
    "Vendite in crescita", "Vendite in crescita del 10%",
    "Vendite in forte crescita", "Vendite in forte calo",
    "Vendite in crescita del 10,5%", "Ricavi in calo del 0.25%",
    *_MODIFIED_TREND_TITLES,
])
def test_english_insight_rejects_italian_trend(title):
    insight = {"source": "llm", "text": "Revenue increased this quarter.", "title": title}
    result = _generate_display_fields(insight, locale="en-US")
    assert result == {"success": False, "error": generator.MESSAGES["en-US"]["unavailable"],
                      "insights": [], "cacheHit": False}


def test_italian_trend_title_with_period_qualifier_is_valid_only_in_italian():
    insight = {"source": "llm", "text": "Il fatturato è aumentato.",
               "title": "Vendite in crescita nel trimestre"}
    result = _generate_display_fields(insight, locale="it-IT")
    assert result["success"] is True
    assert result["insights"] == [insight]

    result = _generate_display_fields(insight, locale="en-US")
    assert result == {"success": False, "error": generator.MESSAGES["en-US"]["unavailable"],
                      "insights": [], "cacheHit": False}


@pytest.mark.parametrize("fields", [
    {"title": "Sales in growth"},
    {"title": "Revenue in decline"},
    {"title": "Sales in crescita"},
    {"title": "Sales in forte crescita"},
    {"title": "Vendite in rapid crescita"},
    {"title": "Vendite in forte growth"},
    {"title": "**Vendite in forte crescita**"},
    {"title": "Vendite in forte crescita this quarter"},
    {"title": "Vendite in forte crescita del 10%%"},
    {"title": "Vendite in lieve calo del 10,%"},
    {"title": "Vendite in lieve calo del 10% this quarter"},
    {"title": "Sales in lieve calo del 10%"},
    {"metric": "Vendite in lieve calo del 10%"},
    {"title": "Vendite in forte crescita", "text": "Revenue increased this quarter."},
    {"title": "Vendite in forte crescita", "opportunities": [{"title": "Sales in decline"}]},
    {"metric": "Vendite in forte crescita"},
    {"action_items": ["Vendite in forte calo"]},
    {"title": "Vendite in forte calo this quarter"},
    {"title": "**Vendite in forte calo**"},
    {"title": "**Vendite in crescita**"},
    {"title": "**Vendite in crescita del 10%**"},
    {"title": "Vendite in crescita del 10% this quarter"},
    {"title": "Vendite in crescita del 10%%"},
    {"title": "Vendite in crescita del 10,%"},
    {"title": "Vendite in crescita del 10,5.2%"},
    {"title": "Vendite in crescita del 10,5% this quarter"},
    {"title": "Vendite in crescita del 10,5%", "text": "Revenue increased this quarter."},
    {"title": "Vendite in crescita del 10%", "text": "Revenue increased this quarter."},
    {"title": "Vendite in crescita 销量"},
    {"title": "Vendite in crescita", "text": "Revenue increased this quarter."},
    {"text": "Vendite in crescita"},
    {"title": "Vendite in crescita", "opportunities": [{"title": "Sales in decline"}]},
])
def test_italian_display_language_rejections(fields):
    insight = {"source": "llm", "text": "Il fatturato è aumentato.", **fields}
    result = _generate_display_fields(insight, locale="it-IT")
    assert result == {"success": False, "error": generator.MESSAGES["it-IT"]["unavailable"],
                      "insights": [], "cacheHit": False}


@pytest.mark.parametrize("locale", ["zh-CN", "en-US", "it-IT"])
def test_display_language_cache_version(monkeypatch, locale):
    key = Mock()
    monkeypatch.setattr(generator, "result_key", key)
    service = object.__new__(generator.InsightGenerator)
    service.model_override = "offline"
    service._result_key(Mock(locale=locale), "business-insight", [{"quantity": 1}],
                        [], None, None, 1, None, None, None)
    expected = generator.INSIGHT_PROMPT_VERSION
    if locale != "zh-CN":
        expected += ":display-language-v2"
    assert key.call_args.kwargs["prompt_version"] == expected


@pytest.mark.parametrize("kwargs,body,title,action", [
    ({"locale": "en-US"}, "Revenue increased this quarter.", "Sales growth", "Check the inventory"),
    ({"locale": "en-US"}, "Revenue increased this quarter.", "Sales in growth", "Check the inventory"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Vendite in crescita del 10%", "Controllare le scorte"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Vendite in crescita del 10,5%", "Controllare le scorte"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Ricavi in calo del 0.25%", "Controllare le scorte"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Vendite", "Controllare le scorte"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Vendite", "Controllare scorte"),
    ({"locale": "en-US"}, "Revenue increased this quarter.", "Sales", "Scorte"),
    ({"locale": "en-US"}, "Revenue increased this quarter.", "Scorte: 10", "Scorte."),
    ({"locale": "en-US"}, "Revenue increased this quarter.", "Scorte SKU-42", "春风门店 Scorte!"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Vendite in crescita", "Controllare le scorte"),
    ({"locale": "it-IT"}, "Il fatturato è aumentato.", "Ricavi in calo", "Controllare le scorte"),
    ({"locale": "en-US"}, "Revenue increased this quarter.", "SKU-42", "Check the inventory"),
    ({}, "本季度收入增加", "销售增长", "检查库存"),
])
def test_localized_insight_display_fields(kwargs, body, title, action):
    insight = {
        "source": "llm", "text": body, "title": title, "dimension": "春风门店",
        "action_items": [action], "risk_alerts": [{"severity": "high", "mitigation": action}],
        "opportunities": [{"description": body + " 春风门店", "potential_impact": "+10%"}],
        "sensitivity_analysis": [{"factor": title, "current_value": "10 kg"}],
    }
    result = _generate_display_fields(insight, **kwargs)
    assert result["success"] is True
    assert result["insights"] == [insight]
