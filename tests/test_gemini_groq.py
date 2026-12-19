"""Gemini (primary) + Groq (secondary) provider tests.

All offline: httpx.AsyncClient is monkeypatched with a capturing fake,
so request shape, auth headers, response parsing, sanitised errors and
fallback are verified without network or real keys. Fake keys below are
test strings; several tests assert they never leak into errors/logs.
"""
import asyncio
import json
import logging

import pytest
from conftest import TEAMS

from app.config import Settings, validate_provider_url
from app.gateway import Gateway
from app.providers import (GeminiProvider, GroqProvider, MockProvider,
                           ProviderError, build_providers, cost_usd)

GEMINI_KEY = "test-gemini-key-SECRET"
GROQ_KEY = "test-groq-key-SECRET"
MSGS = [{"role": "system", "content": "be terse"},
        {"role": "user", "content": "hello"},
        {"role": "assistant", "content": "hi there"},
        {"role": "user", "content": "route this"}]


class _FakeResponse:
    def __init__(self, status, payload):
        self.status_code = status
        self.text = payload if isinstance(payload, str) else json.dumps(payload)
        self.content = self.text.encode()

    def json(self):
        return json.loads(self.text)


def _patch_httpx(monkeypatch, handler):
    """handler(url, headers, payload) -> _FakeResponse. Returns call log."""
    import app.providers as providers
    calls = []

    class FakeClient:
        def __init__(self, **kw):
            assert kw.get("follow_redirects") is False
            assert kw.get("timeout") is not None

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def post(self, url, headers=None, json=None):
            calls.append({"url": url, "headers": headers or {}, "json": json})
            return handler(url, headers or {}, json)

    monkeypatch.setattr(providers.httpx, "AsyncClient", FakeClient)
    return calls


def _settings(**kw):
    kw.setdefault("teams", list(TEAMS))
    return Settings(**kw)


def test_gemini_request_shape_auth_and_parse(monkeypatch):
    def handler(url, headers, payload):
        return _FakeResponse(200, {
            "candidates": [{"content": {"role": "model", "parts": [
                {"text": "gemini "}, {"text": "answer"}]}}],
            "usageMetadata": {"promptTokenCount": 11,
                              "candidatesTokenCount": 7,
                              "totalTokenCount": 18},
            "modelVersion": "gemini-2.0-flash-001"})
    calls = _patch_httpx(monkeypatch, handler)
    provider = GeminiProvider(_settings(gemini_api_key=GEMINI_KEY))
    assert provider.configured is True
    result = asyncio.run(provider.complete(MSGS, 128, 0.3))

    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == ("https://generativelanguage.googleapis.com"
                           "/v1beta/models/gemini-2.0-flash:generateContent")
    assert call["headers"] == {"x-goog-api-key": GEMINI_KEY}
    assert GEMINI_KEY not in json.dumps(call["json"])
    payload = call["json"]
    assert payload["systemInstruction"] == {"parts": [{"text": "be terse"}]}
    assert payload["contents"] == [
        {"role": "user", "parts": [{"text": "hello"}]},
        {"role": "model", "parts": [{"text": "hi there"}]},
        {"role": "user", "parts": [{"text": "route this"}]}]
    assert payload["generationConfig"] == {"maxOutputTokens": 128,
                                            "temperature": 0.3}
    assert result.provider == "gemini"
    assert result.model == "gemini-2.0-flash-001"
    assert result.content == "gemini answer"
    assert (result.prompt_tokens, result.completion_tokens) == (11, 7)


def test_groq_request_shape_auth_and_parse(monkeypatch):
    def handler(url, headers, payload):
        return _FakeResponse(200, {
            "model": "llama-3.3-70b-versatile",
            "choices": [{"message": {"role": "assistant",
                                      "content": "groq answer"}}],
            "usage": {"prompt_tokens": 13, "completion_tokens": 5}})
    calls = _patch_httpx(monkeypatch, handler)
    provider = GroqProvider(_settings(groq_api_key=GROQ_KEY))
    assert provider.configured is True
    result = asyncio.run(provider.complete(MSGS, 64, 0.9))

    assert len(calls) == 1
    call = calls[0]
    assert call["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert call["headers"] == {"Authorization": f"Bearer {GROQ_KEY}"}
    assert GROQ_KEY not in json.dumps(call["json"])
    assert call["json"] == {"model": "llama-3.3-70b-versatile",
                             "messages": MSGS, "max_tokens": 64,
                             "temperature": 0.9}
    assert result.provider == "groq"
    assert result.content == "groq answer"
    assert (result.prompt_tokens, result.completion_tokens) == (13, 5)


@pytest.mark.parametrize("provider_cls,key_field,key", [
    (GeminiProvider, "gemini_api_key", GEMINI_KEY),
    (GroqProvider, "groq_api_key", GROQ_KEY),
])
def test_provider_error_never_leaks_key(monkeypatch, caplog,
                                        provider_cls, key_field, key):
    body = json.dumps({"error": f"key {key} rejected for org-internal"})
    _patch_httpx(monkeypatch, lambda *a: _FakeResponse(401, body))
    provider = provider_cls(_settings(**{key_field: key}))
    with caplog.at_level(logging.WARNING, logger="gateway.providers"):
        with pytest.raises(ProviderError) as exc:
            asyncio.run(provider.complete(MSGS, 10, 0.7))
    assert exc.value.status == 401 and not exc.value.retryable
    assert key not in str(exc.value)
    assert "org-internal" not in str(exc.value)
    assert key not in caplog.text
    assert "org-internal" not in caplog.text


def test_gemini_failure_falls_back_to_groq(monkeypatch):
    def handler(url, headers, payload):
        if "generativelanguage.googleapis.com" in url:
            return _FakeResponse(503, {"error": "overloaded"})
        return _FakeResponse(200, {
            "choices": [{"message": {"content": "groq saved it"}}],
            "usage": {"prompt_tokens": 3, "completion_tokens": 4}})
    calls = _patch_httpx(monkeypatch, handler)
    s = _settings(gemini_api_key=GEMINI_KEY, groq_api_key=GROQ_KEY,
                  max_retries=0)
    gw = Gateway(s, build_providers(s))
    result, trace, rerouted = asyncio.run(gw.route(
        s.provider_chain, MSGS, max_tokens=32, temperature=0.7))
    assert result.provider == "groq" and result.content == "groq saved it"
    assert rerouted is True
    assert [c["url"].split("/")[2] for c in calls] == [
        "generativelanguage.googleapis.com", "api.groq.com"]
    statuses = [(t["provider"], t["status"]) for t in trace]
    assert ("gemini", "failed") in statuses
    assert ("groq", "success") in statuses
    assert GEMINI_KEY not in json.dumps(trace)
    assert GROQ_KEY not in json.dumps(trace)


def test_malformed_gemini_response_falls_back_to_mock(monkeypatch):
    _patch_httpx(monkeypatch,
                 lambda *a: _FakeResponse(200, {"unexpected": True}))
    s = _settings(gemini_api_key=GEMINI_KEY, max_retries=0)
    gw = Gateway(s, {"gemini": GeminiProvider(s), "mock": MockProvider()})
    result, trace, rerouted = asyncio.run(gw.route(
        ["gemini", "mock"], MSGS, max_tokens=10, temperature=0.7))
    assert result.provider == "mock" and rerouted is True
    assert trace[0]["status"] == "failed"


def test_default_chain_and_unconfigured_providers_skipped():
    s = _settings()  # no provider keys at all
    assert s.provider_chain == ["gemini", "groq", "openai", "anthropic",
                                "ollama", "mock"]
    providers = build_providers(s)
    assert list(providers) == s.provider_chain
    assert [n for n, p in providers.items() if p.configured] == ["mock"]
    gw = Gateway(s, providers)
    result, trace, rerouted = asyncio.run(gw.route(
        s.provider_chain, MSGS, max_tokens=10, temperature=0.7))
    assert result.provider == "mock" and rerouted is False
    skipped = [t["provider"] for t in trace
               if t["status"] == "skipped_not_configured"]
    assert skipped == ["gemini", "groq", "openai", "anthropic", "ollama"]


def test_env_configures_gemini_and_groq(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", GEMINI_KEY)
    monkeypatch.setenv("GROQ_API_KEY", GROQ_KEY)
    monkeypatch.delenv("PROVIDER_CHAIN", raising=False)
    monkeypatch.delenv("GEMINI_MODEL", raising=False)
    monkeypatch.delenv("GROQ_MODEL", raising=False)
    s = Settings.from_env()
    assert s.provider_chain[:2] == ["gemini", "groq"]
    assert s.gemini_model == "gemini-2.0-flash"
    assert s.groq_model == "llama-3.3-70b-versatile"
    providers = build_providers(s)
    assert providers["gemini"].configured is True
    assert providers["groq"].configured is True
    # Keys are config, not display data: never in the provider repr/model.
    assert GEMINI_KEY not in providers["gemini"].model
    assert GROQ_KEY not in providers["groq"].model


def test_gemini_groq_ssrf_allowlist_and_model_validation():
    assert validate_provider_url(
        "gemini", "https://generativelanguage.googleapis.com/v1beta")
    assert validate_provider_url("groq", "https://api.groq.com/openai/v1")
    for provider, url in [
            ("gemini", "https://evil.example.com/v1beta"),
            ("gemini", "http://generativelanguage.googleapis.com/v1beta"),
            ("groq", "https://api.openai.com/v1"),      # cross-provider
            ("groq", "https://169.254.169.254/latest")]:
        with pytest.raises(ValueError):
            validate_provider_url(provider, url)
    with pytest.raises(ValueError):
        _settings(gemini_model="../../etc/passwd")
    with pytest.raises(ValueError):
        _settings(groq_model="model?key=leak")


def test_gemini_groq_pricing_estimates_present():
    assert cost_usd("gemini", 1000, 1000) == pytest.approx(0.0005)
    assert cost_usd("groq", 1000, 1000) == pytest.approx(0.00138)
