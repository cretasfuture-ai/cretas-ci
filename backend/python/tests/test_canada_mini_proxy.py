"""Tests for the unified qwen4:35b-a3b canada-mini proxy (priority queue + reasoning_effort)."""
import http.client
import importlib.util
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

import pytest


def _load_proxy(monkeypatch, *, aliases=None, model=None, extra=""):
    if model is None:
        monkeypatch.delenv("CRETAS_LLM_MODEL", raising=False)
    else:
        monkeypatch.setenv("CRETAS_LLM_MODEL", model)
    if aliases is None:
        monkeypatch.delenv("CRETAS_LLM_ALIASES", raising=False)
    else:
        monkeypatch.setenv("CRETAS_LLM_ALIASES", aliases)
    monkeypatch.setenv("CRETAS_LLM_EXTRA_MODELS", extra)
    monkeypatch.setenv("CRETAS_LLM_TOKEN", "test-token")
    monkeypatch.setenv("CRETAS_LLM_SLOT_GATE", "1")
    monkeypatch.setenv("CRETAS_LLM_MIN_USEFUL_MS", "0")
    monkeypatch.setenv("CRETAS_LLM_MIN_USEFUL_MS_MAIN", "0")
    path = Path(__file__).resolve().parents[3] / "docs/ops/local-llm-canada-mini/proxy.py"
    spec = importlib.util.spec_from_file_location("canada_mini_proxy_p0", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_default_unified_model_and_aliases(monkeypatch):
    mod = _load_proxy(monkeypatch)
    assert mod.MODEL == "qwen4:35b-a3b"
    assert set(mod.SLOTS) == {"qwen4:35b-a3b"}
    assert mod._resolve_model("qwen3:8b") == "qwen4:35b-a3b"
    assert mod._resolve_model("qwen3.8:27b-cretas16k") == "qwen4:35b-a3b"
    assert mod._resolve_model("qwen3.8:27b") == "qwen4:35b-a3b"
    assert mod._resolve_model("qwen4:35b-a3b") == "qwen4:35b-a3b"
    assert mod._resolve_model("unknown:1b") is None


def test_router_and_proxy_agree_on_priority_header(monkeypatch):
    from common import llm_router

    mod = _load_proxy(monkeypatch)
    assert llm_router._LOCAL_PRIORITY_HEADER == mod.PRIORITY_HEADER
    assert llm_router._local_priority_for(llm_router.SLOT.DECISION) == "high"
    assert llm_router._local_priority_for(llm_router.SLOT.CHAT) == "high"
    assert llm_router._local_priority_for(llm_router.SLOT.INSIGHTS) == "low"


def test_priority_slot_high_overtakes_low_and_preserves_fifo(monkeypatch):
    mod = _load_proxy(monkeypatch)
    slot = mod.Slot()
    assert slot.acquire(1.0, priority="low")

    order = []
    lock = threading.Lock()

    def worker(tag, priority, delay):
        time.sleep(delay)
        ok = slot.acquire(5.0, priority=priority)
        assert ok
        with lock:
            order.append(tag)
        time.sleep(0.05)
        slot.release()

    threads = [
        threading.Thread(target=worker, args=("low-1", "low", 0.02)),
        threading.Thread(target=worker, args=("low-2", "low", 0.05)),
        threading.Thread(target=worker, args=("high-1", "high", 0.08)),
        threading.Thread(target=worker, args=("normal-1", "normal", 0.11)),
        threading.Thread(target=worker, args=("high-2", "high", 0.14)),
    ]
    for t in threads:
        t.start()
    time.sleep(0.25)
    slot.release()
    for t in threads:
        t.join(10)

    assert order == ["high-1", "high-2", "normal-1", "low-1", "low-2"]
    assert slot.waiting() == 0


def test_priority_slot_timeout_cleans_up(monkeypatch):
    mod = _load_proxy(monkeypatch)
    slot = mod.Slot()
    assert slot.acquire(1.0, priority="high")
    assert slot.acquire(0.15, priority="low") is False
    assert slot.waiting() == 0
    slot.release()
    assert slot.acquire(0.5, priority="normal") is True
    slot.release()


@pytest.mark.parametrize(
    "raw,expected",
    [
        (None, "none"),
        ("", "none"),
        ("none", "none"),
        ("low", "low"),
        ("MEDIUM", "medium"),
        ("high", "high"),
        ("extreme", "none"),
        (123, "none"),
    ],
)
def test_reasoning_effort_sanitizer(monkeypatch, raw, expected):
    mod = _load_proxy(monkeypatch)
    req = {} if raw is None else {"reasoning_effort": raw}
    assert mod._sanitize_reasoning_effort(req) == expected
    assert req["reasoning_effort"] == expected


def test_proxy_http_health_alias_and_reasoning_passthrough(monkeypatch):
    mod = _load_proxy(monkeypatch)
    seen = []

    class FakeOllama(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            seen.append(body)
            data = json.dumps({"choices": [{"message": {"content": "ok"}}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    ollama = ThreadingHTTPServer(("127.0.0.1", 0), FakeOllama)
    proxy = ThreadingHTTPServer(("127.0.0.1", 0), mod.H)
    for srv in (ollama, proxy):
        srv.daemon_threads = True
        threading.Thread(target=srv.serve_forever, daemon=True).start()
    mod.OLLAMA = ollama.server_address
    try:
        conn = http.client.HTTPConnection(*proxy.server_address, timeout=5)
        conn.request("GET", "/health", headers={"Authorization": "Bearer test-token"})
        r = conn.getresponse()
        health = json.loads(r.read())
        assert r.status == 200 and health["priority_queue"] is True and health["model"] == "qwen4:35b-a3b"
        conn.close()

        conn = http.client.HTTPConnection(*proxy.server_address, timeout=5)
        conn.request(
            "POST",
            "/v1/chat/completions",
            json.dumps({
                "model": "qwen3.8:27b-cretas16k",
                "messages": [{"role": "user", "content": "hi"}],
                "reasoning_effort": "low",
                "enable_thinking": True,
                "logprobs": True,
            }),
            {
                "Authorization": "Bearer test-token",
                "Content-Type": "application/json",
                "X-Cretas-Priority": "high",
            },
        )
        r = conn.getresponse()
        assert r.status == 200
        r.read()
        conn.close()

        assert len(seen) == 1
        assert seen[0]["model"] == "qwen4:35b-a3b"
        assert seen[0]["reasoning_effort"] == "low"
        assert "enable_thinking" not in seen[0]
        assert "logprobs" not in seen[0]
        assert seen[0]["keep_alive"] == -1
    finally:
        for srv in (proxy, ollama):
            srv.shutdown()
            srv.server_close()
