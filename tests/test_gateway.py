"""Behavioural tests: auth, budgets, rate limits, fallback routing,
circuit breaker, cost accounting and Prometheus metrics. All run offline
against the deterministic Mock provider (plus simulated failures)."""
from conftest import KEY, make_client


def chat(client, key=KEY, **body):
    body.setdefault("prompt", "Explain token buckets in one line")
    return client.post("/v1/chat", json=body, headers=key)


# --- health / discovery ---------------------------------------------------
def test_health_is_minimal_and_public(client):
    # Provider/model/config detail must not leak to unauthenticated scanners.
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok", "service": "llm-gateway"}
    assert client.get("/ready").status_code == 200


def test_providers_endpoint_shows_circuit_state(client):
    assert client.get("/v1/providers").status_code == 401
    r = client.get("/v1/providers", headers=KEY)
    assert r.json()["rate_limit_backend"] == "in-memory"
    by_name = {p["name"]: p for p in r.json()["providers"]}
    assert by_name["mock"]["configured"] is True
    assert by_name["gemini"]["configured"] is False  # no key in test
    assert by_name["groq"]["configured"] is False
    assert by_name["openai"]["configured"] is False
    assert r.status_code == 200
    names = [p["name"] for p in r.json()["providers"]]
    assert names == ["gemini", "groq", "openai", "anthropic",
                     "ollama", "mock"]
    assert r.json()["chain"] == names  # default chain order
    assert all(p["circuit_breaker"]["state"] == "closed"
               for p in r.json()["providers"])


def test_frontend_served_at_root(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "LLM Gateway" in r.text


# --- auth -------------------------------------------------------------------
def test_missing_api_key_is_401(client):
    assert client.post("/v1/chat", json={"prompt": "hi"}).status_code == 401


def test_wrong_api_key_is_401(client):
    assert chat(client, key={"X-API-Key": "nope"}).status_code == 401


def test_bearer_token_auth_accepted(client):
    r = chat(client, key={"Authorization": "Bearer test-platform-key"})
    assert r.status_code == 200


# --- happy path + accounting ------------------------------------------------
def test_chat_routes_to_mock_without_keys_and_accounts_cost(client):
    r = chat(client)
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "mock"
    assert data["fallback_used"] is False  # unconfigured providers are skipped
    assert data["usage"]["total_tokens"] > 0
    assert data["cost_usd"] > 0
    assert data["budget_remaining_usd"] < 5.0
    statuses = [t["status"] for t in data["trace"]]
    # gemini/groq/openai/anthropic/ollama all unconfigured in tests
    assert statuses.count("skipped_not_configured") == 5
    assert statuses[-1] == "success"


def test_mock_is_deterministic(client):
    a, b = chat(client).json(), chat(client).json()
    assert a["content"] == b["content"]
    assert a["usage"] == b["usage"]


def test_usage_accumulates_requests_tokens_and_spend(client):
    chat(client)
    chat(client, prompt="second request here")
    r = client.get("/v1/usage", headers=KEY)
    assert r.status_code == 200
    u = r.json()
    assert u["requests"] == 2
    assert u["tokens_used"] > 0 and u["spent_usd"] > 0
    assert u["budget_remaining_usd"] == round(5.0 - u["spent_usd"], 6)
    assert len(u["recent_requests"]) == 2


def test_messages_payload_accepted_and_empty_payload_422(client):
    r = client.post("/v1/chat", headers=KEY, json={
        "messages": [{"role": "system", "content": "be brief"},
                     {"role": "user", "content": "hello gateway"}]})
    assert r.status_code == 200
    assert client.post("/v1/chat", headers=KEY, json={}).status_code == 422


# --- budget gate --------------------------------------------------------------
def test_budget_exceeded_returns_402(client):
    r = chat(client, key={"X-API-Key": "test-tiny-key"})
    assert r.status_code == 402
    assert r.json()["detail"] == "team budget exceeded"


# --- rate limiting ------------------------------------------------------------
def test_token_bucket_rate_limit_returns_429_with_retry_after(client):
    key = {"X-API-Key": "test-burst-key"}  # capacity 2
    assert chat(client, key=key).status_code == 200
    assert chat(client, key=key).status_code == 200
    r = chat(client, key=key)
    assert r.status_code == 429
    assert int(r.headers["Retry-After"]) >= 1
    assert r.json()["retry_after_s"] > 0


# --- fallback routing -----------------------------------------------------------
def test_unknown_provider_in_chain_is_rejected(client):
    # Strict allowlist validation: typos fail loudly instead of silently
    # routing somewhere the caller did not ask for.
    r = chat(client, providers=["no-such-provider", "mock"])
    assert r.status_code == 422


def test_fallback_reroutes_and_reports_trace(client):
    # Real fallback needs two configured providers; register a second mock
    # under the ollama slot by pointing the chain at mock twice is not
    # possible, so simulate failure on a duplicated-name chain via a
    # dedicated app where openai is 'configured' with a fake key and its
    # HTTP call is forced to fail by the demo toggle.
    from app.config import Settings
    from app.main import create_app
    from fastapi.testclient import TestClient
    from conftest import TEAMS
    import tempfile, os
    settings = Settings(db_path=os.path.join(tempfile.mkdtemp(), "t.db"),
                        teams=list(TEAMS), retry_base_delay_s=0.001,
                        openai_api_key="sk-test-not-real",
                        provider_chain=["openai", "mock"])
    c = TestClient(create_app(settings))
    r = c.post("/v1/chat", headers=KEY, json={
        "prompt": "route around the outage", "simulate_failure": ["openai"]})
    assert r.status_code == 200
    data = r.json()
    assert data["provider"] == "mock"
    assert data["fallback_used"] is True
    statuses = [(t["provider"], t["status"]) for t in data["trace"]]
    assert ("openai", "failed") in statuses
    assert ("openai", "exhausted") in statuses
    assert statuses[-1] == ("mock", "success")


def test_all_providers_failed_returns_502_with_trace(client):
    r = chat(client, providers=["mock"], simulate_failure=["mock"])
    assert r.status_code == 502
    assert r.json()["trace"][-1]["status"] == "exhausted"


def test_retries_happen_before_fallback(client):
    r = chat(client, providers=["mock"], simulate_failure=["mock"])
    attempts = [t for t in r.json()["trace"] if t["status"] == "failed"]
    assert len(attempts) == 2  # initial attempt + 1 retry (default)


# --- circuit breaker ------------------------------------------------------------
def test_circuit_opens_after_threshold_and_fails_fast(tmp_path):
    c = make_client(tmp_path, circuit_failure_threshold=2,
                    circuit_reset_timeout_s=60, max_retries=0)
    for _ in range(2):
        assert chat(c, providers=["mock"],
                    simulate_failure=["mock"]).status_code == 502
    # Third request: breaker open -> no attempt, straight to circuit_open.
    r = chat(c, providers=["mock", "ollama"])
    assert r.status_code == 502
    assert r.json()["trace"][0]["status"] == "circuit_open"
    providers = {p["name"]: p for p in c.get("/v1/providers", headers=KEY).json()["providers"]}
    assert providers["mock"]["circuit_breaker"]["state"] == "open"


def test_circuit_recovers_after_cooldown(tmp_path):
    c = make_client(tmp_path, circuit_failure_threshold=1,
                    circuit_reset_timeout_s=0.05, max_retries=0)
    assert chat(c, providers=["mock"],
                simulate_failure=["mock"]).status_code == 502
    import time
    time.sleep(0.08)  # half-open trial now allowed
    r = chat(c, providers=["mock"])
    assert r.status_code == 200
    providers = {p["name"]: p for p in c.get("/v1/providers", headers=KEY).json()["providers"]}
    assert providers["mock"]["circuit_breaker"]["state"] == "closed"


# --- metrics ----------------------------------------------------------------------
def test_prometheus_metrics_format_and_counters(client):
    chat(client)
    chat(client, key={"X-API-Key": "bad"})  # rejected counter
    r = client.get("/metrics")
    assert r.status_code == 200
    assert "text/plain" in r.headers["content-type"]
    body = r.text
    assert "# TYPE gateway_requests_total counter" in body
    assert 'gateway_requests_total{provider="mock",status="ok"} 1' in body
    assert 'gateway_rejected_total{reason="auth"} 1' in body
    assert "gateway_request_latency_ms_bucket" in body
    assert 'gateway_circuit_state{provider="mock"} 0' in body
    assert 'gateway_team_budget_remaining_usd{team="platform"}' in body
    assert "gateway_cost_usd_total" in body
