"""LLM Gateway with Fallback Routing — FastAPI entry point.

Every LLM request runs through here: per-team API-key auth -> token-bucket
rate limit -> atomic budget reservation -> provider chain (Gemini /
Groq / OpenAI / Anthropic / Ollama / Mock) with retries, circuit breakers and fallback ->
cost/latency accounting in SQLite -> Prometheus metrics. Runs with zero
keys via the Mock provider.

Security posture: security headers + CSP on every response, request-size
cap, strict input validation (message count/total size, known providers
only, no extra fields), failed-auth throttling, generic 500s, structured
JSON logs that never contain prompts or keys, /health is minimal and
public while provider detail and /metrics are authenticated, CORS off
unless an explicit allowlist is configured, and APP_ENV=production
refuses demo keys / simulated failures / public metrics (see config.py).

Run:  uvicorn app.main:app --reload   (then open http://127.0.0.1:8000/)
"""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import re
import time
import uuid
from pathlib import Path

from fastapi import FastAPI, Header, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from .config import KNOWN_PROVIDERS, Settings
from .db import Database
from .gateway import AllProvidersFailed, Gateway
from .metrics import Metrics
from .providers import build_providers, cost_usd
from .ratelimit import InMemoryTokenBucket, make_rate_limiter
from .telemetry import Telemetry

log = logging.getLogger("gateway")
FRONTEND_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
FRONTEND_INDEX = FRONTEND_DIST / "index.html"
MAX_MESSAGES = 20
MAX_TOTAL_CONTENT_CHARS = 20_000
_REQUEST_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
_IDEMPOTENCY_RE = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def _log(event: str, **fields) -> None:
    """Structured JSON log line. Callers must never pass prompts/keys."""
    log.info(json.dumps({"event": event, **fields}, default=str))


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: str = Field(pattern="^(system|user|assistant)$")
    content: str = Field(min_length=1, max_length=MAX_TOTAL_CONTENT_CHARS)


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prompt: str | None = Field(default=None, min_length=1,
                               max_length=MAX_TOTAL_CONTENT_CHARS)
    messages: list[Message] | None = Field(default=None, max_length=MAX_MESSAGES)
    providers: list[str] | None = Field(default=None, max_length=len(KNOWN_PROVIDERS))
    simulate_failure: list[str] = Field(default=[], max_length=len(KNOWN_PROVIDERS))
    max_tokens: int = Field(default=256, ge=1, le=4096)
    temperature: float = Field(default=0.7, ge=0.0, le=2.0)

    @field_validator("providers", "simulate_failure")
    @classmethod
    def _known_providers(cls, v):
        if v is None:
            return v
        cleaned: list[str] = []
        for name in v:
            name = str(name).strip().lower()
            if name not in KNOWN_PROVIDERS:
                raise ValueError(f"unknown provider: {name!r}")
            if name not in cleaned:
                cleaned.append(name)
        return cleaned

    @model_validator(mode="after")
    def _validate_payload(self):
        if self.messages is not None and not self.messages:
            raise ValueError("messages must not be empty")
        total = sum(len(m.content) for m in self.messages or [])
        if total > MAX_TOTAL_CONTENT_CHARS:
            raise ValueError(
                f"total message content exceeds {MAX_TOTAL_CONTENT_CHARS} chars")
        if self.prompt is not None and not self.prompt.strip():
            raise ValueError("prompt must not be blank")
        return self

    def resolved_messages(self) -> list[dict]:
        if self.messages:
            return [m.model_dump() for m in self.messages]
        if self.prompt:
            return [{"role": "user", "content": self.prompt}]
        raise ValueError("provide either 'prompt' or 'messages'")


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings.from_env()
    if not settings.teams:
        from .config import default_teams
        settings.teams = default_teams()
    settings.validate_for_startup()   # fail closed in production
    db = Database(settings.db_path)
    db.seed_teams(settings.teams)
    gateway = Gateway(settings, build_providers(settings))
    limiter = make_rate_limiter(settings.redis_url)
    auth_limiter = InMemoryTokenBucket()   # failed-auth throttle per IP
    metrics = Metrics()
    telemetry = Telemetry(settings.otel_enabled)

    app = FastAPI(title="LLM Gateway with Fallback Routing", version="1.1.0",
                  docs_url=None if settings.production else "/docs",
                  redoc_url=None, openapi_url=None if settings.production
                  else "/openapi.json")
    app.state.settings, app.state.db = settings, db
    app.state.gateway, app.state.limiter, app.state.metrics = gateway, limiter, metrics

    if settings.cors_origins:  # explicit allowlist only; never "*"
        app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins,
                           allow_methods=["GET", "POST"],
                           allow_headers=["Content-Type", "X-API-Key",
                                          "Authorization", "Idempotency-Key"],
                           allow_credentials=False, max_age=600)

    @app.middleware("http")
    async def security_and_limits(request: Request, call_next):
        incoming = request.headers.get("x-request-id", "")
        request_id = incoming if _REQUEST_ID_RE.match(incoming) \
            else f"req_{uuid.uuid4().hex[:16]}"
        request.state.request_id = request_id
        length = request.headers.get("content-length")
        if length is not None:
            try:
                too_big = int(length) > settings.max_body_bytes
            except ValueError:
                too_big = True
            if too_big:
                return JSONResponse(
                    {"detail": "request body too large", "id": request_id},
                    status_code=413,
                    headers={"X-Request-ID": request_id})
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = \
            "camera=(), microphone=(), geolocation=()"
        # Built React frontend: scripts are same-origin files only (no
        # inline script). 'unsafe-inline' remains for style only because
        # Ant Design / ApexCharts inject style elements at runtime.
        response.headers["Content-Security-Policy"] = (
            "default-src 'self'; script-src 'self'; "
            "style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
            "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; "
            "form-action 'self'")
        if request.url.path.startswith(("/v1/", "/metrics")):
            response.headers["Cache-Control"] = "no-store"
        return response

    @app.exception_handler(Exception)
    async def unhandled(request: Request, exc: Exception):
        request_id = getattr(request.state, "request_id", "req_unknown")
        log.exception("unhandled error request_id=%s path=%s",
                      request_id, request.url.path)
        return JSONResponse({"detail": "internal server error",
                             "id": request_id}, status_code=500)

    def authenticate(request: Request, x_api_key, authorization) -> dict:
        key = None
        if x_api_key:
            key = x_api_key.strip()
        elif authorization and authorization.lower().startswith("bearer "):
            key = authorization[7:].strip()
        team = db.team_by_key(key) if key and len(key) <= 256 else None
        if not team:
            metrics.reject("auth")
            ip = request.client.host if request.client else "unknown"
            allowed, _, _ = auth_limiter.try_acquire(
                f"auth:{ip}", capacity=30, refill_per_sec=0.5)
            _log("auth_failed", ip=ip, path=request.url.path)
            if not allowed:
                raise HTTPException(429, "too many failed authentication "
                                         "attempts; retry later")
            raise HTTPException(401, "missing or invalid API key "
                                     "(send X-API-Key or Authorization: Bearer)")
        return team

    def usage_view(team: dict) -> dict:
        u = db.usage(team["team_id"])
        return {
            "team_id": team["team_id"], "team": team["name"],
            "requests": u["requests"], "fallbacks": u["fallbacks"],
            "tokens_used": u["tokens"], "token_budget": team["token_budget"],
            "spent_usd": round(u["spent_usd"], 6),
            "budget_usd": team["budget_usd"],
            "budget_remaining_usd": round(team["budget_usd"] - u["spent_usd"], 6),
            "rate_limit": {
                "capacity": team["rate_capacity"],
                "refill_per_min": round(team["rate_refill_per_sec"] * 60, 2),
                "tokens_available": round(limiter.peek(
                    team["team_id"], team["rate_capacity"],
                    team["rate_refill_per_sec"]), 2),
                "backend": limiter.backend,
            },
        }

    @app.get("/", include_in_schema=False)
    def index():
        if FRONTEND_INDEX.exists():
            return FileResponse(FRONTEND_INDEX, media_type="text/html")
        return JSONResponse(
            {"service": "llm-gateway", "docs": "/docs",
             "frontend": "not built — run: cd frontend && npm install && "
                         "npm run build"})

    # Built frontend assets (JS/CSS/images), same-origin only.
    if (FRONTEND_DIST / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"),
                  name="frontend-assets")

    @app.get("/health")
    def health():
        # Minimal + public: no provider/model/config detail for scanners.
        return {"status": "ok", "service": "llm-gateway"}

    @app.get("/ready")
    def ready():
        db_ok = db.ping()
        any_provider = any(p.configured for p in gateway.providers.values())
        ok = db_ok and any_provider
        return JSONResponse(
            {"status": "ready" if ok else "not_ready",
             "database": db_ok, "provider_configured": any_provider},
            status_code=200 if ok else 503)

    @app.get("/v1/providers")
    def providers(request: Request,
                  x_api_key: str | None = Header(default=None),
                  authorization: str | None = Header(default=None)):
        authenticate(request, x_api_key, authorization)
        return {"chain": settings.provider_chain,
                "rate_limit_backend": limiter.backend,
                "providers": [
                    {"name": n, "model": p.model, "configured": p.configured,
                     "circuit_breaker": gateway.breakers[n].snapshot()}
                    for n, p in gateway.providers.items()]}

    @app.get("/v1/usage")
    def usage(request: Request,
              x_api_key: str | None = Header(default=None),
              authorization: str | None = Header(default=None)):
        team = authenticate(request, x_api_key, authorization)
        view = usage_view(team)
        view["recent_requests"] = db.recent(team["team_id"])
        return view

    @app.get("/metrics", response_class=PlainTextResponse)
    def prometheus_metrics(authorization: str | None = Header(default=None),
                           x_metrics_token: str | None = Header(default=None)):
        # Per-team spend/budget gauges are sensitive: token-gated whenever
        # METRICS_TOKEN is set, and production refuses to start without one.
        if settings.metrics_token:
            supplied = x_metrics_token or (
                authorization[7:].strip()
                if authorization and authorization.lower().startswith("bearer ")
                else "")
            if not hmac.compare_digest(supplied, settings.metrics_token):
                raise HTTPException(401, "metrics token required")
        teams = [usage_view(t) for t in db.list_teams()]
        return PlainTextResponse(
            metrics.render(db, gateway.breakers, teams),
            media_type="text/plain; version=0.0.4")

    @app.post("/v1/chat")
    async def chat(body: ChatRequest, request: Request,
                   x_api_key: str | None = Header(default=None),
                   authorization: str | None = Header(default=None),
                   idempotency_key: str | None = Header(default=None)):
        started = time.perf_counter()
        request_id = request.state.request_id
        team = authenticate(request, x_api_key, authorization)
        if body.simulate_failure and not settings.allow_simulated_failures:
            raise HTTPException(403, "simulated failures are disabled")
        try:
            messages = body.resolved_messages()
        except ValueError as exc:
            raise HTTPException(422, str(exc)) from exc
        chain = body.providers or settings.provider_chain

        # Idempotency: same team + key + payload replays the stored
        # response without re-spending; same key + different payload 409s.
        idem_claimed = False
        if idempotency_key is not None:
            if not _IDEMPOTENCY_RE.match(idempotency_key):
                raise HTTPException(422, "invalid Idempotency-Key header")
            payload_hash = hashlib.sha256(json.dumps(
                body.model_dump(), sort_keys=True).encode()).hexdigest()
            state, stored = db.claim_idempotency(
                team["team_id"], idempotency_key, payload_hash)
            if state == "replay":
                return JSONResponse(stored, headers={"Idempotent-Replay": "true"})
            if state == "conflict":
                raise HTTPException(409, "Idempotency-Key already used with "
                                         "a different payload")
            if state == "in_progress":
                raise HTTPException(409, "identical request already in progress")
            idem_claimed = True

        def fail_response(payload: dict, status: int, headers=None):
            if idem_claimed:
                db.release_idempotency(team["team_id"], idempotency_key)
            return JSONResponse(payload, status_code=status, headers=headers or {})

        allowed, remaining, retry_after = limiter.try_acquire(
            team["team_id"], team["rate_capacity"], team["rate_refill_per_sec"])
        if not allowed:
            metrics.reject("rate_limit")
            return fail_response(
                {"detail": "rate limit exceeded for team",
                 "team": team["team_id"], "id": request_id,
                 "retry_after_s": round(retry_after, 2)},
                429, {"Retry-After": str(max(1, round(retry_after)))})

        # Atomic worst-case reservation: concurrent requests cannot
        # overspend between the budget check and the accounting write.
        est_cost, est_tokens = gateway.estimate(chain, messages, body.max_tokens)
        reservation = db.try_reserve(team, est_cost, est_tokens)
        if reservation is None:
            metrics.reject("budget")
            u = db.usage(team["team_id"])
            return fail_response(
                {"detail": "team budget exceeded", "team": team["team_id"],
                 "id": request_id,
                 "spent_usd": round(u["spent_usd"], 6),
                 "budget_usd": team["budget_usd"],
                 "tokens_used": u["tokens"],
                 "token_budget": team["token_budget"]}, 402)

        try:
            with telemetry.span("gateway.chat", {"team": team["team_id"]}):
                result, trace, fallback_used = await gateway.route(
                    chain, messages, max_tokens=body.max_tokens,
                    temperature=body.temperature,
                    simulate_failure=body.simulate_failure)
        except AllProvidersFailed as exc:
            db.release_reservation(reservation)
            latency = (time.perf_counter() - started) * 1000
            db.log_request(req_id=request_id, team_id=team["team_id"],
                           provider=None, model=None, prompt_tokens=0,
                           completion_tokens=0, cost_usd=0, latency_ms=latency,
                           status="failed", fallback_used=True, trace=exc.trace)
            metrics.observe_latency(latency)
            _log("chat_failed", request_id=request_id, team=team["team_id"],
                 latency_ms=round(latency, 2))
            return fail_response(
                {"detail": "all providers failed", "id": request_id,
                 "trace": exc.trace}, 502)
        except BaseException:
            db.release_reservation(reservation)
            if idem_claimed:
                db.release_idempotency(team["team_id"], idempotency_key)
            raise

        cost = cost_usd(result.provider, result.prompt_tokens,
                        result.completion_tokens)
        latency = (time.perf_counter() - started) * 1000
        db.settle_reservation(
            reservation, req_id=request_id, team_id=team["team_id"],
            provider=result.provider, model=result.model,
            prompt_tokens=result.prompt_tokens,
            completion_tokens=result.completion_tokens, cost_usd=cost,
            latency_ms=latency, status="ok", fallback_used=fallback_used,
            trace=trace)
        metrics.observe_latency(latency)
        after = usage_view(team)
        response = {
            "id": request_id, "team": team["team_id"],
            "provider": result.provider, "model": result.model,
            "content": result.content,
            "usage": {"prompt_tokens": result.prompt_tokens,
                      "completion_tokens": result.completion_tokens,
                      "total_tokens": result.prompt_tokens
                      + result.completion_tokens},
            "cost_usd": round(cost, 6),
            "latency_ms": round(latency, 2),
            "fallback_used": fallback_used,
            "trace": trace,
            "budget_remaining_usd": after["budget_remaining_usd"],
            "rate_limit_remaining": round(remaining, 2),
        }
        if idem_claimed:
            db.complete_idempotency(team["team_id"], idempotency_key, response)
        _log("chat_ok", request_id=request_id, team=team["team_id"],
             provider=result.provider, fallback_used=fallback_used,
             cost_usd=round(cost, 6), latency_ms=round(latency, 2))
        return response

    return app


app = create_app()
