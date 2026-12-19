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
