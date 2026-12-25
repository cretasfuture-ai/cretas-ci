#!/usr/bin/env python3
"""Cretas local-LLM auth proxy (canada-mini). Loopback only, bearer-token.

  client (47, through the reverse tunnel) -> 127.0.0.1:11500 -> ollama 127.0.0.1:11434

Unified model (2026-12-25): qwen4:35b-a3b (25 GB resident on Apple M4 Pro MLX runner).
Replaces both qwen3:8b (10 GB) and qwen3.8:27b-cretas16k (16 GB) with one permanently
resident GPU slot, faster JSON/reasoning throughput, and no dual-model eviction contention.
Legacy model names are aliased transparently to qwen4:35b-a3b while callers migrate.

P0 upgrade (2026-12-25):
  * Priority-aware single physical runner slot via `X-Cretas-Priority`:
      high   (rank 0) — interactive intent / chat / mapper / chart / extraction
      normal (rank 1) — default when absent or unrecognized
      low    (rank 2) — scheduled daily/weekly batch reports (e.g. SLOT.INSIGHTS)
    Strict FIFO arrival order is preserved within the same priority rank.
  * Safe `reasoning_effort` passthrough: allows {"none", "low", "medium", "high"};
    missing or invalid values default to "none". Cloud-only fields remain dropped.
  * `X-Cretas-Deadline-Ms` and `X-Cretas-Slot: busy` semantics unchanged.

Rollback:
  cp ~/cretas-llm/proxy.py.bak-20261225-pre-p0 ~/cretas-llm/proxy.py
  launchctl bootout gui/$(id -u)/com.cretas.llm-proxy
  launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.cretas.llm-proxy.plist

Token: ~/cretas-llm/token (0600), or CRETAS_LLM_TOKEN / CRETAS_LLM_TOKEN_FILE env override.
Nothing here ever prints the token.
"""
import heapq
import hmac
import http.client
import json
import os
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LISTEN = ("127.0.0.1", 11500)
OLLAMA = ("127.0.0.1", 11434)
MODEL = os.environ.get("CRETAS_LLM_MODEL", "qwen4:35b-a3b").strip()
RAW_ALIASES = os.environ.get("CRETAS_LLM_ALIASES", "qwen3:8b,qwen3.8:27b-cretas16k,qwen3.8:27b")
MODEL_ALIASES = {
    name.strip(): MODEL
    for name in RAW_ALIASES.split(",")
    if name.strip() and name.strip() != MODEL
}
EXTRA_MODELS = tuple(
    dict.fromkeys(
        m.strip()
        for m in os.environ.get("CRETAS_LLM_EXTRA_MODELS", "").split(",")
        if m.strip() and m.strip() != MODEL and m.strip() not in MODEL_ALIASES
    )
)
EXTRA_KEEP_ALIVE = os.environ.get("CRETAS_LLM_EXTRA_KEEP_ALIVE", "30m")


def _load_token():
    env_tok = os.environ.get("CRETAS_LLM_TOKEN")
    if env_tok is not None:
        return env_tok.strip()
    tok_path = os.environ.get("CRETAS_LLM_TOKEN_FILE") or os.path.expanduser("~/cretas-llm/token")
    with open(tok_path, encoding="utf-8") as fh:
        return fh.read().strip()


TOKEN = _load_token()
MAX_BODY = 512 * 1024
DEADLINE_HEADER = "X-Cretas-Deadline-Ms"
PRIORITY_HEADER = "X-Cretas-Priority"
BUSY_HEADER = "X-Cretas-Slot"
UPSTREAM_TIMEOUT_S = 300.0

PRIORITY_RANKS = {"high": 0, "normal": 1, "low": 2}
ALLOWED_REASONING_EFFORTS = frozenset({"none", "low", "medium", "high"})


def _ms_env(key, default):
    try:
        return max(0.0, int(os.environ.get(key, str(default))) / 1000.0)
    except ValueError:
        return default / 1000.0


MIN_USEFUL_MAIN_S = _ms_env("CRETAS_LLM_MIN_USEFUL_MS_MAIN", 1500)
MIN_USEFUL_S = _ms_env("CRETAS_LLM_MIN_USEFUL_MS", 1500)
SLOT_GATE = os.environ.get("CRETAS_LLM_SLOT_GATE", "1").strip() != "0"
DROP = {"enable_thinking", "thinking_budget", "logprobs", "top_logprobs", "response_format_ext"}


def _resolve_model(requested_model):
    """Map legacy alias to unified MODEL; return None when not served."""
    if requested_model in MODEL_ALIASES:
        return MODEL_ALIASES[requested_model]
    if requested_model == MODEL or requested_model in EXTRA_MODELS:
        return requested_model
    return None


def _served_models():
    return list(dict.fromkeys([MODEL, *sorted(MODEL_ALIASES.keys()), *EXTRA_MODELS]))


def _priority_rank(raw):
    if raw is None:
        return PRIORITY_RANKS["normal"]
    return PRIORITY_RANKS.get(str(raw).strip().lower(), PRIORITY_RANKS["normal"])


def _sanitize_reasoning_effort(req):
    raw = req.get("reasoning_effort")
    if isinstance(raw, str):
        norm = raw.strip().lower()
        if norm in ALLOWED_REASONING_EFFORTS:
            req["reasoning_effort"] = norm
            return norm
    req["reasoning_effort"] = "none"
    return "none"


def _model_names(path):
    conn = http.client.HTTPConnection(*OLLAMA, timeout=0.8 if path == "/api/ps" else 3)
    try:
        conn.request("GET", path)
        response = conn.getresponse()
        if response.status != 200:
            raise OSError(f"ollama {path} returned {response.status}")
        return {model["name"] for model in json.loads(response.read())["models"]}
    finally:
        conn.close()


def _resident_models():
    return _model_names("/api/ps")


def _installed_models():
    return _model_names("/api/tags")


def _warm_model(model):
    conn = http.client.HTTPConnection(*OLLAMA, timeout=180)
    try:
        body = json.dumps({"model": model, "prompt": "", "keep_alive": -1, "options": {"num_ctx": 16384}})
        conn.request("POST", "/api/generate", body, {"Content-Type": "application/json"})
        response = conn.getresponse()
        response.read()
        if response.status != 200:
            raise OSError(f"ollama warmup returned {response.status} for {model}")
    finally:
        conn.close()


def _warm():
    # Keep the unified MODEL permanently resident on GPU (keep_alive=-1).
    while True:
        try:
            if MODEL in _installed_models():
                _warm_model(MODEL)
        except (OSError, http.client.HTTPException, ValueError, KeyError, TypeError) as exc:
            print(f"ollama warmup: {type(exc).__name__}", flush=True)
        time.sleep(60)


class Slot:
    """One physical runner slot, handed out by priority rank then FIFO arrival order.

    A waiter that runs out of time is removed cleanly so it never blocks subsequent waiters.
    """

    def __init__(self):
        self._cond = threading.Condition()
        self._heap = []
        self._seq = 0
        self._held = False

    def acquire(self, timeout, priority="normal"):
        rank = _priority_rank(priority)
        ticket = object()
        end = time.monotonic() + timeout
        with self._cond:
            entry = (rank, self._seq, ticket)
            self._seq += 1
            heapq.heappush(self._heap, entry)
            try:
                while self._held or not self._heap or self._heap[0][2] is not ticket:
                    left = end - time.monotonic()
                    if left <= 0:
                        return False
                    self._cond.wait(left)
                self._held = True
                return True
            finally:
                try:
                    self._heap.remove(entry)
                    heapq.heapify(self._heap)
                except ValueError:
                    pass
                self._cond.notify_all()

    def release(self):
        with self._cond:
            self._held = False
            self._cond.notify_all()

    def waiting(self):
        with self._cond:
            return len(self._heap)


# One physical slot per non-aliased served model (default: single unified MODEL slot).
SLOTS = {m: Slot() for m in dict.fromkeys([MODEL, *EXTRA_MODELS])}


def _deadline_seconds(raw):
    """Header value in ms -> seconds the caller will still wait; None when absent or not a sane number."""
    try:
        seconds = int(str(raw).strip()) / 1000.0
    except (TypeError, ValueError):
        return None
    return min(seconds, UPSTREAM_TIMEOUT_S) if seconds > 0 else None


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *a):  # one line, no headers, no body
        print("%s %s" % (self.command, self.path), flush=True)

    def _send(self, code, obj, headers=()):
        b = json.dumps(obj).encode()
        self.send_response(code)
        for name, value in headers:
            self.send_header(name, value)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def _authed(self):
        got = self.headers.get("Authorization", "")
        return hmac.compare_digest(got.encode(), ("Bearer " + TOKEN).encode())

    def do_GET(self):
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        if self.path == "/v1/models":
            return self._send(200, {"object": "list", "data": [{"id": m, "object": "model"} for m in _served_models()]})
        if self.path == "/health":
            return self._send(200, {
                "ok": True,
                "model": MODEL,
                "aliases": sorted(MODEL_ALIASES.keys()),
                "priority_queue": True,
            })
        self._send(404, {"error": "not_found"})

    def do_POST(self):
        if not self._authed():
            return self._send(401, {"error": "unauthorized"})
        if self.path != "/v1/chat/completions":
            return self._send(404, {"error": "not_found"})
        n = int(self.headers.get("Content-Length") or 0)
        if n <= 0 or n > MAX_BODY:
            return self._send(413, {"error": "bad_length"})
        try:
            req = json.loads(self.rfile.read(n))
        except Exception:
            return self._send(400, {"error": "bad_json"})
        requested_model = req.get("model")
        target_model = _resolve_model(requested_model)
        if target_model is None:
            return self._send(400, {"error": "model_not_served", "served": _served_models()})
        req["model"] = target_model
        if target_model == MODEL:
            req["keep_alive"] = -1
        else:
            req.setdefault("keep_alive", EXTRA_KEEP_ALIVE)
        for k in DROP:
            req.pop(k, None)
        _sanitize_reasoning_effort(req)
        req["stream"] = bool(req.get("stream"))
        options = req.pop("stream_options", None)
        if req["stream"] and isinstance(options, dict) and options.get("include_usage") is True:
            req["stream_options"] = {"include_usage": True}
        started = time.monotonic()
        budget = _deadline_seconds(self.headers.get(DEADLINE_HEADER))
        priority = self.headers.get(PRIORITY_HEADER)
        slot = SLOTS.get(target_model) if SLOT_GATE else None
        useful = MIN_USEFUL_MAIN_S if target_model == MODEL else MIN_USEFUL_S
        wait = UPSTREAM_TIMEOUT_S if budget is None else budget - min(useful, budget / 2)
        if slot is not None and not slot.acquire(wait, priority=priority):
            print(
                "slot busy model=%s req=%s priority=%s waited_ms=%d waiting=%d"
                % (target_model, requested_model, (priority or "normal").strip().lower(), (time.monotonic() - started) * 1000, slot.waiting()),
                flush=True,
            )
            return self._send(503, {"error": "local_busy"}, [(BUSY_HEADER, "busy")])
        try:
            self._forward(req, target_model, requested_model, budget, started)
        finally:
            if slot is not None:
                slot.release()

    def _forward(self, req, target_model, requested_model, budget, started):
        timeout = UPSTREAM_TIMEOUT_S
        if budget is not None and not req["stream"]:
            timeout = max(0.05, budget - (time.monotonic() - started))
        up = http.client.HTTPConnection(*OLLAMA, timeout=timeout)
        answering = False
        try:
            up.request("POST", "/v1/chat/completions", json.dumps(req), {"Content-Type": "application/json"})
            r = up.getresponse()
            data = None if req["stream"] else r.read()
            answering = True
            self.send_response(r.status)
            self.send_header("Content-Type", r.getheader("Content-Type", "application/json"))
            if req["stream"]:
                self.send_header("Transfer-Encoding", "chunked")
                self.end_headers()
                while True:
                    chunk = r.read1(1024)
                    if not chunk:
                        break
                    self.wfile.write(b"%x\r\n" % len(chunk) + chunk + b"\r\n")
                    self.wfile.flush()
                self.wfile.write(b"0\r\n\r\n")
            else:
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except socket.timeout:
            up.close()
            print("deadline exceeded req=%s target=%s after_ms=%d" % (requested_model, target_model, (time.monotonic() - started) * 1000), flush=True)
            try:
                if not answering:
                    self._send(504, {"error": "deadline_exceeded"})
            except Exception:
                pass
        except Exception:
            try:
                if not answering:
                    self._send(502, {"error": "upstream_unavailable"})
            except Exception:
                pass
        finally:
            up.close()


if __name__ == "__main__":
    threading.Thread(target=_warm, daemon=True).start()
    ThreadingHTTPServer(LISTEN, H).serve_forever()
