"""Routing core: walk the provider chain with circuit-breaker checks,
per-provider retries + jittered exponential backoff, and fallback to the
next provider on failure. Every step lands in a trace returned to the
caller and persisted in the request log.

Hardening: budget estimate is the WORST case across the whole configured
chain (fallback to a pricier provider cannot overspend), duplicate chain
entries are collapsed, only retryable errors are retried, unexpected
provider exceptions are sanitised into fallback instead of a 500, and the
half-open probe slot is always released/recorded.
"""
from __future__ import annotations

import asyncio
import logging
import random
import time

from .circuit import CircuitBreaker
from .config import Settings
from .providers import (BaseProvider, Completion, ProviderError, cost_usd,
                        estimate_tokens)

log = logging.getLogger("gateway.router")
MAX_RETRY_DELAY_S = 5.0


class AllProvidersFailed(Exception):
    def __init__(self, trace: list[dict]):
        super().__init__("all providers in the chain failed or were unavailable")
        self.trace = trace


class Gateway:
    def __init__(self, settings: Settings, providers: dict[str, BaseProvider]):
        self.settings = settings
        self.providers = providers
        self.breakers = {
            name: CircuitBreaker(settings.circuit_failure_threshold,
                                 settings.circuit_reset_timeout_s)
            for name in providers
        }

    @staticmethod
    def dedupe_chain(chain: list[str]) -> list[str]:
        seen: list[str] = []
        for name in chain:
            name = name.strip().lower()
            if name and name not in seen:
                seen.append(name)
        return seen

    def estimate(self, chain: list[str], messages: list[dict],
                 max_tokens: int) -> tuple[float, int]:
        """Worst-case (cost, tokens) across every configured provider in
        the chain — the amount reserved against the team budget before
        routing, so fallback can never spend more than was approved."""
        prompt_tokens = estimate_tokens("\n".join(m["content"] for m in messages))
        est_tokens = prompt_tokens + max_tokens
        costs = [cost_usd(name, prompt_tokens, max_tokens)
                 for name in self.dedupe_chain(chain)
                 if (p := self.providers.get(name)) and p.configured]
        return (max(costs) if costs else 0.0), est_tokens

    def estimate_cost(self, chain, messages, max_tokens) -> float:
        return self.estimate(chain, messages, max_tokens)[0]

    async def route(self, chain: list[str], messages: list[dict], *,
                    max_tokens: int, temperature: float,
                    simulate_failure: list[str] | None = None
                    ) -> tuple[Completion, list[dict], bool]:
        trace: list[dict] = []
        rerouted = False
        for name in self.dedupe_chain(chain):
            provider = self.providers.get(name)
            if provider is None:
                trace.append({"provider": name, "status": "unknown_provider"})
                continue
            if not provider.configured:
                trace.append({"provider": name, "status": "skipped_not_configured",
                              "detail": "no API key / base URL in environment"})
                continue
            breaker = self.breakers[name]
            if not breaker.allow():
                trace.append({"provider": name, "status": "circuit_open",
                              "detail": "failing fast, cooling down"})
                rerouted = True
                continue
            last_error: str | None = None
            outcome_recorded = False
            try:
                for attempt in range(1, self.settings.max_retries + 2):
                    started = time.perf_counter()
                    try:
                        if (simulate_failure and name in simulate_failure
                                and self.settings.allow_simulated_failures):
                            raise ProviderError(
                                name, "simulated failure (demo toggle)", 503)
                        result = await provider.complete(
                            messages, max_tokens, temperature)
                    except ProviderError as exc:
                        last_error = str(exc)
                        trace.append({
                            "provider": name, "status": "failed",
                            "attempt": attempt,
                            "latency_ms": round(
                                (time.perf_counter() - started) * 1000, 2),
                            "error": last_error})
                        if not exc.retryable:
                            break  # 4xx config/auth: retrying cannot help
                        if attempt <= self.settings.max_retries:
                            delay = min(
                                MAX_RETRY_DELAY_S,
                                self.settings.retry_base_delay_s
                                * (2 ** (attempt - 1)))
                            # Full jitter: concurrent failures must not
                            # retry in lockstep (retry storm).
                            await asyncio.sleep(random.uniform(0, delay)
                                                if delay else 0)
                        continue
                    except Exception as exc:  # provider bug / malformed data
                        log.exception("provider %s raised unexpectedly", name)
                        last_error = f"{name}: internal provider error"
                        trace.append({
                            "provider": name, "status": "failed",
                            "attempt": attempt,
                            "latency_ms": round(
                                (time.perf_counter() - started) * 1000, 2),
                            "error": last_error})
                        break
                    breaker.record_success()
                    outcome_recorded = True
                    trace.append({
                        "provider": name, "status": "success",
                        "attempt": attempt, "model": result.model,
                        "latency_ms": round(result.latency_ms, 2)})
                    return result, trace, rerouted
            except BaseException:
                # Cancellation etc.: don't leak the half-open probe slot.
                if not outcome_recorded:
                    breaker.release_probe()
                raise
            breaker.record_failure()
            rerouted = True
            trace.append({"provider": name, "status": "exhausted",
                          "detail": f"falling back after retries: {last_error}"})
        raise AllProvidersFailed(trace)
