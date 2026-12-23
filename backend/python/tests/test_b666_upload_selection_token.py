"""B666 upload-source proof contract tests.

These tests stay offline: the Gold presence decision and upload ownership lookup
are injected, while the actual opaque HMAC receipt/expiry implementation is exercised.
"""

from datetime import datetime, timedelta, timezone
import time
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from starlette.requests import Request

from smartbi.api import chat


SECRET = "b666-test-secret-that-is-long-enough"


def _settings(monkeypatch, secret=SECRET):
    monkeypatch.setattr(chat, "get_settings", lambda: SimpleNamespace(jwt_secret=secret))


def test_token_is_bound_to_user_factory_and_upload_and_has_five_minute_ttl(monkeypatch):
    _settings(monkeypatch)
    token = chat._issue_upload_selection_token("F006", 42, 9001)

    assert chat._valid_upload_selection_token(token, "F006", 42, 9001)
    assert not chat._valid_upload_selection_token(token, "F006", 43, 9001)
    assert not chat._valid_upload_selection_token(token, "F007", 42, 9001)
    assert not chat._valid_upload_selection_token(token, "F006", 42, 9002)
    encoded = token.split(".", 1)[0]
    import base64, json
    claims = json.loads(base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4)))
    assert 295 <= claims["e"] - int(time.time()) <= 300


@pytest.mark.asyncio
async def test_token_endpoint_issues_bound_receipt_after_owned_upload_and_authorization(monkeypatch):
    _settings(monkeypatch)
    request = SimpleNamespace(
        state=SimpleNamespace(factory_id="F006", user_id=42, role="factory_super_admin"),
        json=lambda: _json_body({"uploadId": 9001}),
    )
    monkeypatch.setattr(chat, "_has_analytics_read_permission", lambda *_args: _true())
    monkeypatch.setattr(chat, "_require_owned_upload_id", lambda *_args: _owned(9001))
    result = await chat.issue_upload_source_token(request)
    assert result["success"] is True
    assert chat._valid_upload_selection_token(result["uploadSelectionToken"], "F006", 42, 9001)


def test_expired_or_tampered_or_missing_secret_token_is_rejected(monkeypatch):
    _settings(monkeypatch)
    expired = chat._issue_upload_selection_token("F006", 42, 9001)
    issued_at = time.time()
    monkeypatch.setattr(chat.time, "time", lambda: issued_at + 301)
    assert not chat._valid_upload_selection_token(expired, "F006", 42, 9001)
    assert not chat._valid_upload_selection_token(expired + "x", "F006", 42, 9001)
    monkeypatch.setattr(chat, "get_settings", lambda: SimpleNamespace(jwt_secret=""))
    assert not chat._valid_upload_selection_token("anything", "F006", 42, 9001)
    with pytest.raises(HTTPException) as exc:
        chat._issue_upload_selection_token("F006", 42, 9001)
    assert exc.value.status_code == 503


def test_gold_default_upload_is_blocked_before_stream_response(monkeypatch):
    request = Request({"type": "http", "method": "POST", "path": "/api/chat/general-analysis-stream", "headers": []})
    request.state.factory_id = "F006"
    request.state.user_id = 42
    request.state.role = "factory_super_admin"
    monkeypatch.setattr(chat, "_require_owned_upload_id", lambda *_args: _owned(9001))
    monkeypatch.setattr(chat, "_serves_gold_primary", lambda *_args: _gold(True))
    monkeypatch.setattr(chat, "_has_analytics_read_permission", lambda *_args: _true())

    with pytest.raises(HTTPException) as exc:
        # No token, despite the legacy explicit boolean/default route.
        import asyncio
        asyncio.run(chat.general_analysis_stream(
            chat.GeneralAnalysisRequest(sheet_id="9001", upload_explicitly_selected=True), request))
    assert exc.value.status_code == 403
    assert exc.value.detail["code"] == "GOLD_UPLOAD_SELECTION_REQUIRED"


@pytest.mark.parametrize("body", [
    {"auto_select_upload": True},
    {"chart_context": {"session_id": "s", "upload_id": 9001}},
])
def test_gold_auto_or_chart_source_cannot_bypass_click_proof(monkeypatch, body):
    request = Request({"type": "http", "method": "POST", "path": "/api/chat/general-analysis-stream", "headers": []})
    request.state.factory_id = "F006"
    request.state.user_id = 42
    request.state.role = "factory_super_admin"
    monkeypatch.setattr(chat, "_require_owned_upload_id", lambda *_args: _none_upload())
    monkeypatch.setattr(chat, "_serves_gold_primary", lambda *_args: _gold(True))
    import asyncio
    with pytest.raises(HTTPException) as exc:
        asyncio.run(chat.general_analysis_stream(chat.GeneralAnalysisRequest(**body), request))
    assert exc.value.status_code == 403


def test_non_gold_keeps_legacy_default_selection(monkeypatch):
    monkeypatch.setattr(chat, "_serves_gold_primary", lambda *_args: _gold(False))
    request = chat.GeneralAnalysisRequest(sheet_id="9001", source_scope="default_upload")
    assert request.has_selected_upload(9001)


async def _owned(upload_id):
    return upload_id


async def _none_upload():
    return None


async def _gold(value):
    return value


@pytest.mark.asyncio
async def test_gold_policy_flag_gates_lookup_and_fails_closed_when_enabled(monkeypatch):
    monkeypatch.delenv("SMARTBI_GOLD_READ_PRIMARY_ENABLED", raising=False)
    monkeypatch.setattr("smartbi.config.get_pg_pool", lambda: (_ for _ in ()).throw(AssertionError("no DB")))
    assert not await chat._serves_gold_primary("F006")

    monkeypatch.setenv("SMARTBI_GOLD_READ_PRIMARY_ENABLED", "true")
    monkeypatch.setattr("smartbi.config.get_pg_pool", lambda: _none_pool())
    with pytest.raises(HTTPException) as exc:
        await chat._serves_gold_primary("F006")
    assert exc.value.status_code == 503


async def _none_pool():
    return None


@pytest.mark.asyncio
@pytest.mark.parametrize("req", [
    chat.GeneralAnalysisRequest(),
    chat.GeneralAnalysisRequest(context={"ask_chart_probe": {"upload_id": 9001}}),
])
async def test_gold_gate_rejects_unbound_fallback_and_probe_before_source_lookup(monkeypatch, req):
    http_request = Request({"type": "http", "method": "POST", "path": "/", "headers": []})
    http_request.state.user_id = 42
    http_request.state.role = "factory_super_admin"
    monkeypatch.setattr(chat, "_serves_gold_primary", lambda *_args: _gold(True))
    monkeypatch.setattr(chat, "_has_analytics_read_permission", lambda *_args: _true())
    with pytest.raises(HTTPException) as exc:
        await chat._enforce_gold_upload_proof(req, http_request, "F006", None, "en-US")
    assert exc.value.status_code == 403


async def _true():
    return True


@pytest.mark.asyncio
@pytest.mark.parametrize("body", [
    {"allow_tenant_data_fallback": False, "batch_cost": True},
    {"data": [{"value": 12}], "allow_tenant_data_fallback": False},
    {"data": [{"value": 12}]},
])
async def test_no_upload_job_needs_no_interactive_grant(monkeypatch, body):
    def forbidden(*args):
        pytest.fail("non-upload job must not query policy or user grants")
    monkeypatch.setattr(chat, "_serves_gold_primary", forbidden)
    monkeypatch.setattr(chat, "_has_analytics_read_permission", forbidden)
    req = chat.GeneralAnalysisRequest(**body)
    assert await chat._enforce_gold_upload_proof(req, Request({"type": "http"}), "F006", None, "en-US") is req


async def _json_body(body):
    return body
