"""Exercise production HTTP middleware, JSON and SSE with offline failures."""
import asyncio
import json
from unittest.mock import AsyncMock

import httpx
import pytest

from common.llm_router import LocalModelBusy


@pytest.mark.asyncio
@pytest.mark.parametrize("header,busy,mini,admin", [
    ("en-US", "AI is busy", "Local AI is busy", "contact your administrator"),
    ("en-US;q=0.2, it-IT", "L’AI è occupata", "L’AI locale è occupata", "Contatta l’amministratore"),
    ("fr-FR", "AI 正忙", "本地 AI 正忙", "请联系管理员"),
    ("", "AI 正忙", "本地 AI 正忙", "请联系管理员"),
])
async def test_failure_language(monkeypatch, header, busy, mini, admin):
    import main
    from llm.api import endpoints
    from llm import f006_mini_provider

    monkeypatch.setenv("INTERNAL_API_SECRET", "offline-test")
    monkeypatch.setenv("F006_BOSS_MINI_ENABLED", "1")
    lock = asyncio.Lock()
    monkeypatch.setattr(f006_mini_provider, "_inflight", lock)
    # A busy request must not inspect or preempt a real background lease.
    monkeypatch.setattr(f006_mini_provider.shadow_gate, "preempt_shadow", AsyncMock())

    async def fail(slot, *args, **kwargs):
        raise LocalModelBusy(slot.value, ["private"], reason=reason)

    async def stream(*args, **kwargs):
        await fail(*args, **kwargs)
        yield

    monkeypatch.setattr(endpoints, "call_chain", fail)
    monkeypatch.setattr(endpoints, "call_chain_stream", stream)
    headers = {"X-Internal-Secret": "offline-test", "X-Factory-Id": "F006",
               "X-User-Id": "7", "X-User-Role": "factory_super_admin"}
    if header:
        headers["Accept-Language"] = header
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=main.app), base_url="http://test",
                                 headers=headers) as api:
        body = {"slot": "chat", "messages": [{"role": "user", "content": "test"}]}
        for reason, expected in (("local_busy", busy), ("local_unavailable", admin)):
            response = await api.post("/api/llm/chat", json=body)
            assert response.status_code == 503, response.text
            data = response.json()
            assert data["success"] is False and data["data"]["reason"] == reason
            assert expected in data["message"]
            response = await api.post("/api/llm/chat-stream", json=body)
            event = json.loads(response.text.splitlines()[0].removeprefix("data: "))
            assert event["type"] == "error" and event["reason"] == reason
            assert expected in event["message"]
        async with lock:
            response = await api.post("/api/llm/f006-boss-question-stream", json={"question": "test"})
        event = json.loads(response.text.splitlines()[0].removeprefix("data: "))
        assert event["type"] == "error" and event["code"] == "MINI_BUSY"
        assert mini in event["message"]
    assert str(LocalModelBusy("chat", [])) == "AI 正忙，请稍后再试"


def _has_cjk(text: str) -> bool:
    import re
    return bool(re.search(r"[\u4e00-\u9fff]", text or ""))


def test_all_ai_failure_messages_have_zero_cjk_for_en_and_it():
    from common.ai_failures import MESSAGES

    assert MESSAGES
    for key, localized in MESSAGES.items():
        assert {"zh-CN", "en-US", "it-IT"} <= localized.keys(), key
        assert _has_cjk(localized["zh-CN"]), key
        assert not _has_cjk(localized["en-US"]), f"{key}: {localized['en-US']!r}"
        assert not _has_cjk(localized["it-IT"]), f"{key}: {localized['it-IT']!r}"


@pytest.mark.parametrize("locale,expected", [
    ("zh-CN", "AI 分析未完整生成，请重试。"),
    ("en-US", "The AI analysis was incomplete. Please try again."),
    ("it-IT", "L’analisi AI è incompleta. Riprova."),
])
def test_orchestrator_incomplete_notice_locale(locale, expected):
    from smartbi.agent.orchestrator import InsightResponse, RESULT_SOURCE_LLM

    resp = InsightResponse(
        answer="ok",
        source=RESULT_SOURCE_LLM,
        tokens=1,
        tokens_used_today=1,
        tokens_cap=100,
        elapsed_ms=5,
        finish_reason="length",
        locale=locale,
    ).to_dict()
    assert resp["source"] == "degraded"
    assert expected in resp["answer"]
    if locale != "zh-CN":
        assert not _has_cjk(resp["answer"])


@pytest.mark.asyncio
@pytest.mark.parametrize("locale,busy_text,incomplete_text", [
    ("zh-CN", "AI 正忙，请稍后再试", "AI 分析未完整生成，请重试。"),
    ("en-US", "AI is busy. Please try again later.", "The AI analysis was incomplete. Please try again."),
    ("it-IT", "L’AI è occupata. Riprova più tardi.", "L’analisi AI è incompleta. Riprova."),
])
async def test_orchestrator_stream_failure_locales(monkeypatch, locale, busy_text, incomplete_text):
    from datetime import date
    from types import SimpleNamespace
    from smartbi.agent.orchestrator import AgentOrchestrator

    class _FakeBudget:
        async def check_budget(self, _fid):
            return SimpleNamespace(blocked=False, tokens_used=0, tokens_cap=100)

        async def consume(self, _fid, _tokens):
            return SimpleNamespace(blocked=False, tokens_used=1, tokens_cap=100)

    class _FakeCache:
        async def get(self, *_a, **_kw):
            return None

        async def put(self, *_a, **_kw):
            return None

    orch = AgentOrchestrator(
        pool=None,
        llm_base_url="http://localhost",
        llm_api_key="test",
        llm_model="test",
        budget_tracker=_FakeBudget(),
        cache=_FakeCache(),
        locale=locale,
    )
    monkeypatch.setattr(orch, "_gather_data", AsyncMock(return_value={
        "finance": {"revenue": 100}, "top_products": [], "discount_breakdown": [],
    }))

    async def busy_stream(*_a, **_kw):
        raise LocalModelBusy("insights", ["busy"], reason="local_busy")
        yield  # pragma: no cover

    monkeypatch.setattr(orch, "_call_llm_stream", busy_stream)
    events = [ev async for ev in orch.stream_insight("F006", "summary", (date(2026, 1, 1), date(2026, 1, 2)))]
    error_ev = [ev for ev in events if ev["type"] == "error"][0]
    assert error_ev["message"] == busy_text
    if locale != "zh-CN":
        assert not _has_cjk(error_ev["message"])

    async def incomplete_stream(*_a, **_kw):
        yield {"text": "partial", "completed": False}

    monkeypatch.setattr(orch, "_call_llm_stream", incomplete_stream)
    events = [ev async for ev in orch.stream_insight("F006", "summary", (date(2026, 1, 1), date(2026, 1, 2)))]
    deltas = "".join(ev["text"] for ev in events if ev["type"] == "delta")
    if locale == "zh-CN":
        assert incomplete_text in deltas
    else:
        assert not deltas
        assert events[-1] == {"type": "error", "message": incomplete_text}
        assert not _has_cjk(events[-1]["message"])


@pytest.mark.asyncio
@pytest.mark.parametrize("locale,not_ready_msg,not_ready_ans,fallback,retrieval_prefix,stream_not_ready,stream_interrupted,stream_failed", [
    (
        "zh-CN",
        "知识库服务未初始化",
        "抱歉，知识库服务暂不可用，请稍后重试。",
        "抱歉，暂时无法回答您的问题。请查看操作手册对应章节。",
        "AI 服务暂时不可用，以下是检索到的相关内容：",
        "知识库服务未初始化，请稍后重试",
        "回答生成中断，请重试",
        "回答生成失败，请稍后重试",
    ),
    (
        "en-US",
        "The knowledge base service is not initialized.",
        "Sorry, the knowledge base service is temporarily unavailable. Please try again later.",
        "Sorry, I cannot answer your question right now. Please check the relevant section of the operations manual.",
        "The AI service is temporarily unavailable. Here is the relevant content found:",
        "The knowledge base service is not initialized. Please try again later.",
        "Answer generation was interrupted. Please try again.",
        "Failed to generate the answer. Please try again later.",
    ),
    (
        "it-IT",
        "Il servizio di banca dati non è inizializzato.",
        "Il servizio di banca dati non è al momento disponibile. Riprova più tardi.",
        "Al momento non è possibile rispondere alla domanda. Consulta la sezione corrispondente del manuale operativo.",
        "Il servizio AI è temporaneamente non disponibile. Ecco i contenuti pertinenti trovati:",
        "Il servizio di banca dati non è inizializzato. Riprova più tardi.",
        "La generazione della risposta è stata interrotta. Riprova.",
        "Impossibile generare la risposta. Riprova più tardi.",
    ),
])
async def test_manual_chat_failure_locales(
    monkeypatch, locale, not_ready_msg, not_ready_ans, fallback,
    retrieval_prefix, stream_not_ready, stream_interrupted, stream_failed,
):
    from types import SimpleNamespace
    from common.ai_failures import _language
    from food_kb.api import manual_chat as mc

    token = _language.set(locale)
    try:
        not_ready = mc._not_ready_response()
        assert not_ready["message"] == not_ready_msg
        assert not_ready["answer"] == not_ready_ans
        assert mc._retrieval_unavailable_answer([]) == fallback
        assert mc._retrieval_unavailable_answer(["DOC"]) == f"{retrieval_prefix}\n\nDOC"
        if locale != "zh-CN":
            for text in (not_ready["message"], not_ready["answer"], fallback, retrieval_prefix):
                assert not _has_cjk(text)

        req = mc.ManualChatRequest(question="test question", history=[])
        monkeypatch.setattr(mc, "_prepare_question_and_cache", AsyncMock(return_value=("k", False, None)))
        monkeypatch.setattr(mc, "get_knowledge_retriever", lambda: SimpleNamespace(is_ready=lambda: False))
        chunks = [c async for c in mc._manual_chat_stream_gen(req)]
        err = json.loads(chunks[0].split("data: ", 1)[1].strip())
        assert err == stream_not_ready
        if locale != "zh-CN":
            assert not _has_cjk(err)

        monkeypatch.setattr(mc, "get_knowledge_retriever", lambda: SimpleNamespace(is_ready=lambda: True))
        monkeypatch.setattr(mc, "_prepare_generation", AsyncMock(return_value=mc._PreparedGeneration(
            messages=[{"role": "user", "content": "q"}], max_tokens=100, sources=[], context_parts=[], guard_answer=None,
        )))

        async def interrupted_stream(*_a, **_kw):
            yield {"type": "delta", "text": "partial"}
            raise RuntimeError("boom")

        monkeypatch.setattr("common.llm_router.call_chain_stream", interrupted_stream)
        chunks = [c async for c in mc._manual_chat_stream_gen(req)]
        err_ev = [json.loads(c.split("data: ", 1)[1].strip()) for c in chunks if c.startswith("event: error")][0]
        assert err_ev == stream_interrupted
        if locale != "zh-CN":
            assert not _has_cjk(err_ev)

        monkeypatch.setattr(mc, "_prepare_generation", AsyncMock(side_effect=RuntimeError("boom")))
        chunks = [c async for c in mc._manual_chat_stream_gen(req)]
        err_ev = [json.loads(c.split("data: ", 1)[1].strip()) for c in chunks if c.startswith("event: error")][0]
        assert err_ev == stream_failed
        if locale != "zh-CN":
            assert not _has_cjk(err_ev)
    finally:
        _language.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize("header,expected", [
    ("en-US", "Analysis generation failed. Please try again later."),
    ("it-IT", "Generazione dell’analisi non riuscita. Riprova più tardi."),
    ("zh-CN", "分析生成失败，请稍后重试"),
])
async def test_insight_api_failure_locale(monkeypatch, header, expected):
    from fastapi import FastAPI
    from common.ai_failures import AiFailureLocaleMiddleware
    from smartbi.api import insight as insight_api
    from tests.java_price_policy_stub import install_price_policy

    app = FastAPI()

    @app.middleware("http")
    async def set_test_identity(request, call_next):
        request.state.auth_method = "jwt"
        request.state.factory_id = "F006"
        request.state.user_id = 42
        request.state.role = "factory_super_admin"
        return await call_next(request)

    app.add_middleware(AiFailureLocaleMiddleware)
    app.include_router(insight_api.router, prefix="/api/smartbi/insight")
    monkeypatch.setattr(insight_api.insight_generator, "generate_insights", AsyncMock(side_effect=RuntimeError("boom")))

    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as api:
        policy = install_price_policy(monkeypatch, {"UPLOAD": True})
        resp = await api.post(
            "/api/smartbi/insight/generate",
            json={"data": [{"a": 1}]},
            headers={"Accept-Language": header},
        )
    assert policy.asked == ["UPLOAD"]
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is False
    assert body["error"] == expected
    assert body["message"] == expected
    if header != "zh-CN":
        assert not _has_cjk(body["error"])
