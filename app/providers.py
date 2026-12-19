"""Provider adapters behind one interface.

OpenAI / Anthropic / Ollama are real HTTP adapters (httpx) enabled purely
by environment variables. The Mock provider is deterministic and always
available, so the gateway runs, demos and tests with zero API keys.
Prices are per-1K-token estimates for accounting — update them in one place.

Hardening: provider error bodies are NEVER returned to clients (they can
echo keys/internal detail) — only a sanitised status reaches the trace.
Malformed/oversized provider responses become ProviderError (so fallback
still happens) instead of an uncaught 500. Redirects are not followed
(SSRF), token counts are validated, and timeouts are split connect/read.
"""
from __future__ import annotations

import hashlib
import logging
import math
import time
from dataclasses import dataclass

import httpx

from .config import Settings

log = logging.getLogger("gateway.providers")
MAX_PROVIDER_RESPONSE_BYTES = 1_048_576
MAX_CONTENT_CHARS = 200_000
MAX_TOKEN_COUNT = 1_000_000


class ProviderError(Exception):
    """Sanitised provider failure. `message` is safe to show clients;
    raw upstream detail goes to server logs only (redacted, truncated)."""

    def __init__(self, provider: str, message: str, status: int | None = None):
        super().__init__(f"{provider}: {message}")
        self.provider, self.status, self.message = provider, status, message

    @property
    def retryable(self) -> bool:
        # Network errors (status None), timeouts, rate limits and 5xx are
        # worth a retry; 4xx config/auth errors will fail identically and
        # retrying them only creates a retry storm against the provider.
        return self.status is None or self.status in (408, 409, 429) \
            or self.status >= 500


@dataclass
class Completion:
    provider: str
    model: str
    content: str
    prompt_tokens: int
    completion_tokens: int
    latency_ms: float


def estimate_tokens(text: str) -> int:
    # Words*1.33 alone is gameable: a 20k-char no-space string would count
    # as ~1 token and slip past the budget gate. Take the max with the
    # usual ~4-chars-per-token heuristic.
    return max(1, math.ceil(len(text.split()) * 1.33),
               math.ceil(len(text) / 4))


PRICING: dict[str, tuple[float, float]] = {
    "openai": (0.00015, 0.00060),
    "anthropic": (0.003, 0.015),
    "ollama": (0.0, 0.0),
    "mock": (0.001, 0.002),
}


def cost_usd(provider: str, prompt_tokens: int, completion_tokens: int) -> float:
    pin, pout = PRICING.get(provider, (0.001, 0.002))
    return (max(0, prompt_tokens) * pin
            + max(0, completion_tokens) * pout) / 1000.0


def _valid_tokens(value, fallback: int) -> int:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return fallback
    return max(0, min(int(value), MAX_TOKEN_COUNT))


def _valid_content(provider: str, value) -> str:
    if not isinstance(value, str) or not value:
        raise ProviderError(provider, "malformed response: empty content", 502)
    return value[:MAX_CONTENT_CHARS]


def _valid_model(value, fallback: str) -> str:
    return value[:100] if isinstance(value, str) and value else fallback


class BaseProvider:
    name = "base"
    model = "unknown"

    @property
    def configured(self) -> bool:
        return True

    async def complete(self, messages: list[dict], max_tokens: int,
                       temperature: float) -> Completion:  # pragma: no cover
        raise NotImplementedError


class MockProvider(BaseProvider):
    """Deterministic, offline stand-in: same prompt -> same answer/tokens."""
    name, model = "mock", "mock-1"

    async def complete(self, messages, max_tokens, temperature):
        start = time.perf_counter()
        prompt = "\n".join(m["content"] for m in messages)
        digest = hashlib.sha256(prompt.encode()).hexdigest()[:8]
        last = messages[-1]["content"].strip()
        content = (f"[mock-1 · {digest}] Deterministic demo response to: "
                   f"\"{last[:120]}\" — set OPENAI_API_KEY / ANTHROPIC_API_KEY / "
                   f"OLLAMA_BASE_URL to route to a real model.")
        return Completion(self.name, self.model, content,
                          estimate_tokens(prompt), estimate_tokens(content),
                          (time.perf_counter() - start) * 1000)


class _HttpProvider(BaseProvider):
    def __init__(self, s: Settings):
        self._s = s

    async def _post_json(self, url: str, headers: dict, payload: dict) -> dict:
        timeout = httpx.Timeout(self._s.provider_timeout_s, connect=5.0)
        try:
            async with httpx.AsyncClient(timeout=timeout,
                                         follow_redirects=False) as c:
                r = await c.post(url, headers=headers, json=payload)
        except httpx.HTTPError as exc:
            # Type name only: str(exc) can embed the URL/headers.
            raise ProviderError(self.name,
                                f"network error ({type(exc).__name__})") from exc
        if len(r.content) > MAX_PROVIDER_RESPONSE_BYTES:
            raise ProviderError(self.name, "provider response too large", 502)
        if r.status_code >= 400:
            # Log a truncated body server-side; never leak it to clients.
            log.warning("provider %s HTTP %s: %s", self.name, r.status_code,
                        r.text[:300].replace("\n", " "))
            raise ProviderError(self.name,
                                f"provider returned HTTP {r.status_code}",
                                r.status_code)
        try:
            data = r.json()
        except ValueError as exc:
            raise ProviderError(self.name, "malformed response: not JSON",
                                502) from exc
        if not isinstance(data, dict):
            raise ProviderError(self.name, "malformed response: not an object", 502)
        return data


class OpenAIProvider(_HttpProvider):
    name = "openai"

    def __init__(self, s: Settings):
        super().__init__(s)
        self.model = s.openai_model

    @property
    def configured(self) -> bool:
        return bool(self._s.openai_api_key)

    async def complete(self, messages, max_tokens, temperature):
        start = time.perf_counter()
        data = await self._post_json(
            f"{self._s.openai_base_url}/chat/completions",
            {"Authorization": f"Bearer {self._s.openai_api_key}"},
            {"model": self.model, "messages": messages,
             "max_tokens": max_tokens, "temperature": temperature})
        try:
            content = data["choices"][0]["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise ProviderError(self.name, "malformed response: no choices",
                                502) from exc
        content = _valid_content(self.name, content)
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_text = "\n".join(m["content"] for m in messages)
        return Completion(
            self.name, _valid_model(data.get("model"), self.model), content,
            _valid_tokens(usage.get("prompt_tokens"), estimate_tokens(prompt_text)),
            _valid_tokens(usage.get("completion_tokens"), estimate_tokens(content)),
            (time.perf_counter() - start) * 1000)


class AnthropicProvider(_HttpProvider):
    name = "anthropic"

    def __init__(self, s: Settings):
        super().__init__(s)
        self.model = s.anthropic_model

    @property
    def configured(self) -> bool:
        return bool(self._s.anthropic_api_key)

    async def complete(self, messages, max_tokens, temperature):
        start = time.perf_counter()
        system = "\n".join(m["content"] for m in messages if m["role"] == "system")
        turns = [m for m in messages if m["role"] != "system"] or messages
        payload = {"model": self.model, "max_tokens": max_tokens,
                   "temperature": temperature, "messages": turns}
        if system:
            payload["system"] = system
        data = await self._post_json(
            f"{self._s.anthropic_base_url}/messages",
            {"x-api-key": self._s.anthropic_api_key,
             "anthropic-version": "2023-06-01"},
            payload)
        blocks = data.get("content")
        if not isinstance(blocks, list):
            raise ProviderError(self.name, "malformed response: no content", 502)
        content = _valid_content(
            self.name,
            "".join(b.get("text", "") for b in blocks if isinstance(b, dict)))
        usage = data.get("usage") if isinstance(data.get("usage"), dict) else {}
        prompt_text = "\n".join(m["content"] for m in messages)
        return Completion(
            self.name, _valid_model(data.get("model"), self.model), content,
            _valid_tokens(usage.get("input_tokens"), estimate_tokens(prompt_text)),
            _valid_tokens(usage.get("output_tokens"), estimate_tokens(content)),
            (time.perf_counter() - start) * 1000)


class OllamaProvider(_HttpProvider):
    name = "ollama"

    def __init__(self, s: Settings):
        super().__init__(s)
        self.model = s.ollama_model

    @property
    def configured(self) -> bool:
        return bool(self._s.ollama_base_url)

    async def complete(self, messages, max_tokens, temperature):
        start = time.perf_counter()
        data = await self._post_json(
            f"{self._s.ollama_base_url}/api/chat", {},
            {"model": self.model, "messages": messages, "stream": False,
             "options": {"temperature": temperature, "num_predict": max_tokens}})
        message = data.get("message") if isinstance(data.get("message"), dict) else {}
        content = _valid_content(self.name, message.get("content"))
        prompt_text = "\n".join(m["content"] for m in messages)
        return Completion(
            self.name, _valid_model(data.get("model"), self.model), content,
            _valid_tokens(data.get("prompt_eval_count"), estimate_tokens(prompt_text)),
            _valid_tokens(data.get("eval_count"), estimate_tokens(content)),
            (time.perf_counter() - start) * 1000)


def build_providers(s: Settings) -> dict[str, BaseProvider]:
    return {"openai": OpenAIProvider(s), "anthropic": AnthropicProvider(s),
            "ollama": OllamaProvider(s), "mock": MockProvider()}
