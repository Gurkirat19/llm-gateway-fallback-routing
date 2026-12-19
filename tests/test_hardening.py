"""Regression tests for the security/bug hardening pass: budget races,
SSRF config, error leakage, malformed providers, XSS surface, production
fail-closed, idempotency, circuit half-open probing, and input limits."""
import asyncio
import threading

import pytest
from conftest import KEY, TEAMS, make_client

from app.circuit import CircuitBreaker
from app.config import Settings, TeamSeed, validate_provider_url
from app.db import Database
from app.gateway import Gateway
from app.metrics import _label
from app.providers import (Completion, MockProvider, OpenAIProvider,
                           ProviderError, estimate_tokens)


def chat(client, key=KEY, **body):
    body.setdefault("prompt", "hello gateway")
    return client.post("/v1/chat", json=body, headers=key)


# --- budget race / reservation ---------------------------------------------
def test_concurrent_reservations_cannot_overspend(tmp_path):
    db = Database(str(tmp_path / "race.db"))
    team = TeamSeed("t", "T", "k" * 24, budget_usd=1.0, token_budget=1000,
                    rate_capacity=100, rate_refill_per_sec=100)
    db.seed_teams([team])
    row = db.team_by_key("k" * 24)
    results = []
    threads = [threading.Thread(
        target=lambda: results.append(db.try_reserve(row, 0.6, 100)))
        for _ in range(10)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    # Only one 0.6 reservation fits in a 1.0 budget; the rest must fail.
    assert sum(1 for r in results if r) == 1


def test_reservation_released_on_provider_failure(client):
    r = chat(client, providers=["mock"], simulate_failure=["mock"])
    assert r.status_code == 502
    # Budget untouched and a follow-up request still succeeds.
    assert chat(client, providers=["mock"]).status_code == 200
    usage = client.get("/v1/usage", headers=KEY).json()
    assert usage["requests"] == 1


def test_estimate_is_worst_case_across_chain():
    s = Settings(teams=list(TEAMS), openai_api_key="x",
                 anthropic_api_key="y")
    from app.providers import build_providers
    gw = Gateway(s, build_providers(s))
    msgs = [{"role": "user", "content": "hello world"}]
    cheap, _ = gw.estimate(["openai"], msgs, 1000)
    worst, _ = gw.estimate(["openai", "anthropic"], msgs, 1000)
    assert worst > cheap * 10  # Anthropic pricing dominates the reserve


def test_token_budget_reserves_max_tokens(tmp_path):
    teams = [TeamSeed("small", "Small", "test-small-key", budget_usd=100.0,
                      token_budget=100, rate_capacity=10,
                      rate_refill_per_sec=1)]
    c = make_client(tmp_path, teams=teams)
    r = chat(c, key={"X-API-Key": "test-small-key"}, max_tokens=4096)
    assert r.status_code == 402


def test_estimate_tokens_not_gameable_with_no_spaces():
    assert estimate_tokens("x" * 20_000) >= 5000


# --- SSRF / config validation ------------------------------------------------
@pytest.mark.parametrize("provider,url", [
    ("openai", "http://api.openai.com/v1"),                 # plain http
    ("openai", "https://evil.example.com/v1"),              # wrong host
    ("anthropic", "https://api.openai.com/v1"),             # cross-provider
    ("ollama", "http://169.254.169.254/latest/meta-data"),  # cloud metadata
    ("ollama", "http://user:pass@localhost:11434"),         # credentials
    ("ollama", "http://localhost:11434/?x=1"),              # query
    ("ollama", "file:///etc/passwd"),                       # scheme
    ("ollama", "http://192.168.1.10:11434"),                # LAN http
])
def test_provider_url_ssrf_rejected(provider, url):
    with pytest.raises(ValueError):
        validate_provider_url(provider, url)


def test_provider_url_official_and_localhost_allowed():
    assert validate_provider_url("openai", "https://api.openai.com/v1/")
    assert validate_provider_url("ollama", "http://localhost:11434")
    assert validate_provider_url("openai", "https://proxy.example.com/v1",
                                 allow_custom=True)


def test_invalid_numeric_env_and_chain_rejected():
    with pytest.raises(ValueError):
        Settings(provider_chain=["nope"], teams=list(TEAMS))
    with pytest.raises(ValueError):
        Settings(max_retries=99, teams=list(TEAMS))
    with pytest.raises(ValueError):
        Settings(cors_origins=["*"], teams=list(TEAMS))


def test_production_fails_closed_on_demo_state(tmp_path):
    with pytest.raises(ValueError, match="production refuses"):
        make_client(tmp_path, environment="production")  # test keys, no token
    strong = [TeamSeed(t.team_id, t.name, "S" * 32 + t.team_id,
                       t.budget_usd, t.token_budget, t.rate_capacity,
                       t.rate_refill_per_sec) for t in TEAMS]
    c = make_client(tmp_path, environment="production", teams=strong,
                    allow_simulated_failures=False,
                    metrics_token="M" * 32)
    assert c.get("/health").status_code == 200
    assert c.get("/docs").status_code == 404  # docs off in production


# --- metrics / headers / CORS --------------------------------------------------
def test_metrics_token_gated(tmp_path):
    c = make_client(tmp_path, metrics_token="secret-metrics-token-123")
    assert c.get("/metrics").status_code == 401
    assert c.get("/metrics", headers={
        "Authorization": "Bearer wrong"}).status_code == 401
    assert c.get("/metrics", headers={
        "Authorization": "Bearer secret-metrics-token-123"}).status_code == 200


def test_security_headers_and_request_id(client):
    r = client.get("/health")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert r.headers["x-request-id"].startswith("req_")
    evil = client.get("/health", headers={"X-Request-ID": "bad id\r\nX: y"})
    assert evil.headers["x-request-id"].startswith("req_")
    assert client.get("/v1/usage", headers=KEY).headers[
        "cache-control"] == "no-store"


def test_no_cors_by_default(client):
    r = client.get("/health", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in r.headers


def test_prometheus_label_escaping():
    assert _label('a"b\\c\nd') == 'a\\"b\\\\c\\nd'


# --- input limits ----------------------------------------------------------------
def test_input_limits_enforced(client):
    assert chat(client, prompt="x" * 20_001).status_code == 422
    many = [{"role": "user", "content": "hi"}] * 21
    assert client.post("/v1/chat", json={"messages": many},
                       headers=KEY).status_code == 422
    big = [{"role": "user", "content": "x" * 15_000}] * 2  # total > 20k
    assert client.post("/v1/chat", json={"messages": big},
                       headers=KEY).status_code == 422
    assert client.post("/v1/chat", json={"prompt": "hi", "admin": True},
                       headers=KEY).status_code == 422  # extra field
    assert chat(client, max_tokens=100_000).status_code == 422
    assert chat(client, providers=["mock"] * 9).status_code == 422


def test_oversized_body_413(tmp_path):
    c = make_client(tmp_path, max_body_bytes=1024)
    r = c.post("/v1/chat", json={"prompt": "x" * 5000}, headers=KEY)
    assert r.status_code == 413


def test_simulate_failure_disabled_returns_403(tmp_path):
    c = make_client(tmp_path, allow_simulated_failures=False)
    assert chat(c, providers=["mock"],
                simulate_failure=["mock"]).status_code == 403


def test_duplicate_chain_entries_collapsed(client):
    r = chat(client, providers=["mock", "mock", "mock"])
    assert r.status_code == 200
    assert [t["provider"] for t in r.json()["trace"]] == ["mock"]


def test_failed_auth_throttled(client):
    codes = [chat(client, key={"X-API-Key": "bad"}).status_code
             for _ in range(35)]
    assert codes[0] == 401 and 429 in codes


# --- idempotency -------------------------------------------------------------------
def test_idempotency_replay_no_double_spend(client):
    headers = {**KEY, "Idempotency-Key": "order-123"}
    body = {"prompt": "charge me once", "providers": ["mock"]}
    first = client.post("/v1/chat", json=body, headers=headers)
    second = client.post("/v1/chat", json=body, headers=headers)
    assert first.status_code == second.status_code == 200
    assert second.headers.get("idempotent-replay") == "true"
    assert first.json()["id"] == second.json()["id"]
    assert client.get("/v1/usage", headers=KEY).json()["requests"] == 1
    conflict = client.post("/v1/chat", headers=headers,
                           json={"prompt": "different", "providers": ["mock"]})
    assert conflict.status_code == 409


# --- provider robustness -------------------------------------------------------------
class _FakeResponse:
    def __init__(self, status, text):
        self.status_code, self.text = status, text
        self.content = text.encode()

    def json(self):
        import json as _json
        return _json.loads(self.text)


def _patch_httpx(monkeypatch, response):
    import app.providers as providers

    class FakeClient:
        def __init__(self, **kw):
            assert kw.get("follow_redirects") is False

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            return response

    monkeypatch.setattr(providers.httpx, "AsyncClient", FakeClient)


def test_provider_error_body_never_leaks(monkeypatch):
    secret_body = '{"error":"key sk-live-SECRET rejected for org-internal"}'
    _patch_httpx(monkeypatch, _FakeResponse(401, secret_body))
    provider = OpenAIProvider(Settings(teams=list(TEAMS), openai_api_key="k"))
    with pytest.raises(ProviderError) as exc:
        asyncio.run(provider.complete(
            [{"role": "user", "content": "hi"}], 10, 0.7))
    assert "SECRET" not in str(exc.value)
    assert exc.value.status == 401 and not exc.value.retryable


def test_malformed_provider_response_falls_back(monkeypatch):
    _patch_httpx(monkeypatch, _FakeResponse(200, '{"unexpected": true}'))
    s = Settings(teams=list(TEAMS), openai_api_key="k", max_retries=0)
    gw = Gateway(s, {"openai": OpenAIProvider(s), "mock": MockProvider()})
    result, trace, rerouted = asyncio.run(gw.route(
        ["openai", "mock"], [{"role": "user", "content": "hi"}],
        max_tokens=10, temperature=0.7))
    assert result.provider == "mock" and rerouted is True
    assert trace[0]["status"] == "failed"


def test_non_retryable_error_not_retried():
    class AuthFail(MockProvider):
        name = "mock"
        calls = 0

        async def complete(self, messages, max_tokens, temperature):
            AuthFail.calls += 1
            raise ProviderError("mock", "provider returned HTTP 401", 401)

    s = Settings(teams=list(TEAMS), max_retries=3, retry_base_delay_s=0)
    gw = Gateway(s, {"mock": AuthFail()})
    with pytest.raises(Exception):
        asyncio.run(gw.route(["mock"], [{"role": "user", "content": "hi"}],
                             max_tokens=10, temperature=0.7))
    assert AuthFail.calls == 1  # no retry storm on 401


def test_unexpected_provider_exception_sanitised_and_falls_back():
    class Boom(MockProvider):
        name = "openai"

        async def complete(self, messages, max_tokens, temperature):
            raise RuntimeError("db password hunter2 at 10.0.0.5")

    s = Settings(teams=list(TEAMS), max_retries=0)
    gw = Gateway(s, {"openai": Boom(), "mock": MockProvider()})
    result, trace, _ = asyncio.run(gw.route(
        ["openai", "mock"], [{"role": "user", "content": "hi"}],
        max_tokens=10, temperature=0.7))
    assert result.provider == "mock"
    assert "hunter2" not in str(trace)


# --- circuit breaker ------------------------------------------------------------------
def test_half_open_admits_single_probe():
    breaker = CircuitBreaker(failure_threshold=1, reset_timeout_s=0.01)
    breaker.record_failure()
    assert breaker.allow() is False        # open
    import time
    time.sleep(0.02)
    assert breaker.allow() is True         # the one probe
    assert breaker.allow() is False        # herd rejected while probing
    breaker.record_success()
    assert breaker.allow() is True         # closed again


# --- frontend XSS surface ----------------------------------------------------------------
def test_frontend_escapes_trace_output(client):
    # React frontend (built from the Muse Ant Design template): provider /
    # server text renders as React text nodes, never innerHTML. The served
    # page must load only same-origin built assets, and CSP must not allow
    # inline script.
    r = client.get("/")
    html = r.text
    assert "/assets/" in html and "LLM Gateway" in html
    assert "<script>" not in html.replace('<script type="module"', "")
    csp = r.headers["content-security-policy"]
    assert "script-src 'self';" in csp
    assert "script-src 'self' 'unsafe-inline'" not in csp
    from pathlib import Path
    src = Path(__file__).resolve().parent.parent / "frontend" / "src"
    for f in src.rglob("*.jsx"):
        assert "dangerouslySetInnerHTML" not in f.read_text(), f
    home = (src / "pages" / "Home.jsx").read_text()
    assert "maxLength={20000}" in home
