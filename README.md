# LLM Gateway with Fallback Routing

**🚀 Live Demo:** [https://llm-gateway-fallback-routing.onrender.com](https://llm-gateway-fallback-routing.onrender.com) · 61 tests passing
>
> Free-tier hosting: first load may take ~30–60s to wake. Runs in mock/local mode until the owner adds Gemini/Groq API keys in Render.

> The proxy every LLM request runs through — per-team budgets, rate limits, and provider failover.

A production-shaped LLM gateway built with **FastAPI (Python)**: one endpoint in front of
**Gemini** and **Groq** (primary providers), plus optional OpenAI, Anthropic and
Ollama adapters and a deterministic Mock provider, with per-team API keys,
token-bucket rate limiting, hard USD/token budgets, retries with exponential backoff,
per-provider circuit breakers, fallback routing, cost/latency accounting in SQLite, and
Prometheus metrics for Grafana. It **runs and tests with zero API keys** via the Mock
provider, and lights up real providers purely from environment variables.

![Stack](https://img.shields.io/badge/FastAPI-Python-009688) ![Tests](https://img.shields.io/badge/tests-61%20passing-brightgreen) ![Docker](https://img.shields.io/badge/Docker-compose-2496ED)

## Why this exists

The moment more than one team (or product surface) calls LLMs, you need a choke point that
answers: *who* is calling, *how much* may they spend, *how fast* may they go, and *what
happens when a provider dies*. Scattering provider SDKs and keys across services answers
none of those. This gateway is that choke point — pure infrastructure engineering applied
to AI.

## Architecture

```mermaid
flowchart LR
    subgraph Callers
        A[Platform team]
        B[Product team]
        C[Research team]
    end
    A & B & C -->|X-API-Key| G

    subgraph G["LLM Gateway · FastAPI"]
        AUTH[1 · Auth<br/>SHA-256 hashed team keys] --> RL[2 · Token-bucket<br/>rate limit · 429]
        RL --> BUD[3 · Budget gate<br/>USD + tokens · 402]
        BUD --> ROUTE[4 · Router<br/>retries · backoff · circuit breaker]
        ROUTE --> ACCT[5 · Accounting<br/>tokens · cost · latency · trace]
    end

    ROUTE -->|1st| GEM[Gemini]
    ROUTE -->|fallback| GROQ[Groq]
    ROUTE -->|fallback| OAI[OpenAI · optional]
    ROUTE -->|fallback| ANT[Anthropic · optional]
    ROUTE -->|fallback| OLL[Ollama · local, if configured]
    ROUTE -->|fallback| MOCK[Mock · deterministic, offline]

    ACCT --> DB[(SQLite<br/>request log)]
    G -->|/metrics| PROM[Prometheus] --> GRAF[Grafana]
    RL -.->|optional REDIS_URL| REDIS[(Redis<br/>shared bucket)]
```

**Request lifecycle:** authenticate → rate-limit → budget gate (worst-case cost estimated
*before* spending) → walk the provider chain (skip unconfigured → circuit-breaker check →
attempt with retries/backoff → fall back on failure) → persist tokens/cost/latency/trace →
return the answer with the full routing trace.

## Quickstart (no keys needed)

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
cd frontend && npm install && npm run build && cd ..   # build dashboard once
uvicorn app.main:app --reload
# open http://127.0.0.1:8000/  → gateway dashboard (simulation + live console)
```

Or with Docker (gateway + Redis; Prometheus/Grafana behind a profile):

```bash
docker compose up --build                              # gateway :8000, redis
docker compose --profile observability up --build      # + prometheus :9090, grafana :3000
```

### Seeded demo teams (local use only)

Only SHA-256 hashes of these keys are stored; override them via env before any real deployment.

| Team | Demo API key | Budget | Token budget | Rate limit (burst / refill) |
|---|---|---|---|---|
| Platform | `gw-platform-demo-key` | $5.00 | 200,000 | 10 / 10 per min |
| Product | `gw-product-demo-key` | $2.00 | 80,000 | 6 / 6 per min |
| Research | `gw-research-demo-key` | $1.00 | 40,000 | 4 / 4 per min |
| Tiny (402 demo) | `gw-tiny-demo-key` | ≈ $0 | 10 | 10 / 10 per min |

### Enabling real providers

Copy `.env.example`, set any subset — the chain automatically skips unconfigured
providers. **Gemini and Groq are the primary providers**; OpenAI/Anthropic are optional
extras, and Ollama only joins the chain when `OLLAMA_BASE_URL` is set:

```bash
export GEMINI_API_KEY=...               # GEMINI_MODEL=gemini-2.0-flash (default)
export GROQ_API_KEY=gsk_...             # GROQ_MODEL=llama-3.3-70b-versatile (default)
# Optional extras:
export OPENAI_API_KEY=sk-...            # OPENAI_MODEL=gpt-4o-mini
export ANTHROPIC_API_KEY=sk-ant-...     # ANTHROPIC_MODEL=claude-sonnet-4-5
export OLLAMA_BASE_URL=http://localhost:11434   # OLLAMA_MODEL=llama3.1
export PROVIDER_CHAIN=gemini,groq,openai,anthropic,ollama,mock   # default
```

Gemini/Groq endpoints are fixed official hosts in code
(`generativelanguage.googleapis.com`, `api.groq.com`) — there is no base-URL env for
them, keys travel only in auth headers (`x-goog-api-key` / `Authorization: Bearer`),
and provider error bodies are never returned or logged. Per-provider prices in
`app/providers.py` are **estimates for budget accounting only**, not billing truth.

### Environment variables

| Variable | Default | Purpose |
|---|---|---|
| `GEMINI_API_KEY` | — | **Primary provider key.** Unset = Gemini skipped |
| `GEMINI_MODEL` | `gemini-2.0-flash` | Gemini model id |
| `GROQ_API_KEY` | — | **Secondary provider key.** Unset = Groq skipped |
| `GROQ_MODEL` | `llama-3.3-70b-versatile` | Groq model id |
| `OPENAI_API_KEY` / `OPENAI_MODEL` | — / `gpt-4o-mini` | Optional extra provider |
| `ANTHROPIC_API_KEY` / `ANTHROPIC_MODEL` | — / `claude-sonnet-4-5` | Optional extra provider |
| `OLLAMA_BASE_URL` / `OLLAMA_MODEL` | — / `llama3.1` | Local Ollama; only in chain if base URL set |
| `PROVIDER_CHAIN` | `gemini,groq,openai,anthropic,ollama,mock` | Ordered fallback chain |
| `MAX_RETRIES` / `RETRY_BASE_DELAY_S` | `1` / `0.05` | Per-provider retries + backoff base |
| `PROVIDER_TIMEOUT_S` | `30` | Provider HTTP timeout (connect capped at 5s) |
| `CIRCUIT_FAILURE_THRESHOLD` / `CIRCUIT_RESET_TIMEOUT_S` | `3` / `30` | Circuit breaker tuning |
| `ALLOW_SIMULATED_FAILURES` | `true` (dev) | Demo `simulate_failure` toggle; forced off in prod |
| `GATEWAY_DB_PATH` | `gateway.db` | SQLite path (`/data/gateway.db` in Docker) |
| `REDIS_URL` | — | Optional shared token bucket; unset = in-memory |
| `OTEL_ENABLED` | `false` | OpenTelemetry spans if the SDK is installed |
| `TEAM_PLATFORM_KEY` etc. | documented demo keys | Override seeded team keys before real use |
| `APP_ENV` | `development` | `production` fails closed on demo state (below) |
| `METRICS_TOKEN` | — | Gates `/metrics`; required (20+ chars) in production |
| `CORS_ORIGINS` | empty = CORS off | Explicit origin allowlist, never `*` |
| `ALLOW_CUSTOM_PROVIDER_URLS` | `false` | Allow non-official OpenAI/Anthropic base URLs (SSRF guard) |
| `MAX_BODY_BYTES` | `65536` | Request body cap (413 above) |
| `PORT` | `8000` | Listen port in Docker/Render (`${PORT:-8000}`) |

### Deploying on Render

`render.yaml` is a Render Blueprint (Docker web service, free plan, Singapore,
`/health` health check, auto-deploy). It prompts for `GEMINI_API_KEY` + `GROQ_API_KEY`
(and optionally `OPENAI_API_KEY` / `ANTHROPIC_API_KEY`) as `sync: false` secrets —
keys are never committed. `APP_ENV=development` there is deliberate for the **public
demo**: the documented demo team keys let anyone try the console while per-team
budgets and rate limits cap spend. It is not a production posture — for production
set `APP_ENV=production` with strong `TEAM_*_KEY` values, `METRICS_TOKEN` and
`ALLOW_SIMULATED_FAILURES=false`; the app refuses to start while demo keys remain.

## API

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /` | — | Dashboard frontend (simulation + live modes) |
| `GET /health` | — | Minimal liveness only (no config detail leaks) |
| `GET /ready` | — | Readiness: database reachable + a provider configured |
| `POST /v1/chat` | team key | Route a chat request through the fallback chain |
| `GET /v1/usage` | team key | Spend, tokens, budget remaining, bucket level, recent requests |
| `GET /v1/providers` | team key | Chain order, models, circuit-breaker snapshots, rate-limit backend |
| `GET /metrics` | `METRICS_TOKEN` if set (required in production) | Prometheus text exposition |
| `GET /docs` | — | OpenAPI / Swagger UI |

```bash
# Basic chat (Mock serves it when no provider keys are set)
curl -X POST http://127.0.0.1:8000/v1/chat \
  -H "X-API-Key: gw-platform-demo-key" -H "Content-Type: application/json" \
  -d '{"prompt": "Explain token buckets in one line"}'

# Force a provider failure and watch the fallback (demo toggle, env-gated)
curl -X POST http://127.0.0.1:8000/v1/chat \
  -H "X-API-Key: gw-platform-demo-key" -H "Content-Type: application/json" \
  -d '{"prompt": "route around the outage",
       "providers": ["gemini", "groq", "openai", "anthropic", "ollama", "mock"],
       "simulate_failure": ["gemini", "groq"]}'

# Usage + budget + rate-limit state for your team
curl http://127.0.0.1:8000/v1/usage -H "X-API-Key: gw-platform-demo-key"

# Prometheus metrics (add -H "Authorization: Bearer $METRICS_TOKEN" when set)
curl http://127.0.0.1:8000/metrics
```

**Response shape** — the trace is the point: every hop is auditable.

```json
{
  "id": "req_9f2c…", "team": "platform",
  "provider": "mock", "model": "mock-1",
  "content": "[mock-1 · a1b2c3d4] Deterministic demo response to: …",
  "usage": {"prompt_tokens": 9, "completion_tokens": 31, "total_tokens": 40},
  "cost_usd": 0.000071, "latency_ms": 3.2, "fallback_used": true,
  "trace": [
    {"provider": "gemini", "status": "failed", "attempt": 1, "error": "…503"},
    {"provider": "gemini", "status": "failed", "attempt": 2, "error": "…503"},
    {"provider": "gemini", "status": "exhausted", "detail": "falling back after retries"},
    {"provider": "groq", "status": "skipped_not_configured", "detail": "no API key / base URL in environment"},
    {"provider": "mock", "status": "success", "attempt": 1, "latency_ms": 0.4}
  ],
  "budget_remaining_usd": 4.999929, "rate_limit_remaining": 9.0
}
```

**Error semantics:** `401` missing/invalid key · `429` token bucket empty (with
`Retry-After`) · `402` budget exceeded (nothing spent) · `502` every provider failed or
circuit-open (trace included) · `422` malformed request.

## Frontend

React + Vite + Ant Design 5 dashboard in `frontend/`, built from the
**Muse Ant Design Dashboard** template by Creative Tim (MIT) — not a
hand-rolled layout. Reused from the template: the `Main` shell
(Drawer + Sider + Header + Content + Footer), `Sidenav` (brand, icon menu,
aside-footer help box), `Header` (breadcrumb, search, bell badge, settings
drawer), `Footer`, the ApexCharts `LineChart`/`EChart` components and
configs, the `Home` page pattern (stat `criclebox` row, chart row, table +
Timeline row), `Tables`/`Billing` page patterns, and the template
stylesheets (`main.css`/`responsive.css`). Adapted dark (charcoal +
electric lime, no white backgrounds) via `src/assets/styles/dark.css` and
Ant Design's dark algorithm; React 17→18, Ant Design 4→5, CRA→Vite.
Full attribution: `frontend/ATTRIBUTION.md` +
`frontend/LICENSE-MUSE-ANT-DESIGN-DASHBOARD`. Audited with the Impeccable
detector: 3 findings, all inside the template's own CSS (Open Sans —
overridden in `dark.css`; an RTL-only side-tab rule, unused).

Views: **Dashboard** (stat row, spend-by-provider bar chart, latency area
chart, gateway console, routing-trace Timeline, provider chain table),
**Providers** (chain detail, kill/revive switches), **Billing & Budgets**
(per-team spend/token/bucket table). Header search filters providers; the
bell badge counts fallbacks; the settings drawer holds the mode switch.

- **Simulation mode** virtualises all six providers so failover is
  demonstrable offline; its logic mirrors `app/gateway.py` (retries,
  circuit breaker, budgets, bucket refill).
- **Live API mode** calls the real backend with the demo keys, syncs meters
  from `/v1/usage`, and honestly marks unconfigured providers as *skipped*.
- Auto-detection: served with real keys → Live; served keyless → Simulation
  (labelled, switchable in the console or settings drawer).
- Provider/server text renders as React text nodes (no `innerHTML`), and
  the built assets are served same-origin under a CSP with
  `script-src 'self'` (no inline script).

```bash
cd frontend
npm install
npm run build        # -> frontend/dist, served by FastAPI at /
npm run dev          # optional: Vite dev server, proxies /v1 to :8000
```

## Design decisions

- **Mock-first, keys-optional.** The deterministic Mock provider (same prompt → same
  answer/tokens) makes the whole system demoable and testable offline; real adapters are
  thin `httpx` clients behind the same interface, enabled by env only.
- **Budget gate before spend.** Worst-case cost (prompt estimate + `max_tokens`) is
  checked against remaining budget *before* any provider call, so an over-budget team
  costs $0, not one last expensive request.
- **One circuit failure per request, not per attempt.** Retries shouldn't trip the
  breaker by themselves; the breaker counts *exhausted* providers. OPEN fails fast,
  HALF_OPEN admits a trial after cooldown, success closes it.
- **Skipped ≠ fallback.** An unconfigured provider (no key) is a configuration fact, not
  an outage — `fallback_used` only turns true when a configured provider fails or is
  circuit-open. This keeps the metric meaningful in keyless deployments.
- **Token bucket, two backends.** In-memory by default (correct for one instance);
  setting `REDIS_URL` (with `pip install redis`) moves the same bucket into Redis via an
  atomic Lua script so replicas share one limit. Any Redis failure degrades to in-memory
  and is reported by authenticated `/v1/providers` — rate limiting never takes the gateway down.
- **Metrics without a client library.** `/metrics` renders Prometheus text directly;
  request/cost/token counters are derived from the SQLite log (survive restarts), latency
  histogram and circuit gauges are in-process.
- **OpenTelemetry-ready, dependency-free.** `app/telemetry.py` wraps requests in spans
  only if `opentelemetry` is installed *and* `OTEL_ENABLED=true`; otherwise a no-op.
- **Hashed keys, constant-time compare.** Team keys are SHA-256 hashed at seed time and
  compared with `hmac.compare_digest`; plaintext exists only in this README's demo table
  and your env overrides.

## Security

Hardening pass with regression tests (`tests/test_hardening.py`):

- **Budget race closed.** Requests atomically *reserve* their worst-case
  cost/tokens (max across the whole configured chain, so fallback to a
  pricier provider cannot overspend) inside the same transaction that
  checks spend, then settle or release. Concurrent requests cannot
  overspend a team budget between check and accounting.
- **Production fails closed.** `APP_ENV=production` refuses to start with
  demo team keys, weak (<20 char) keys, simulated failures enabled, or no
  `METRICS_TOKEN`; API docs are disabled and `/metrics` is token-gated.
  `/health` is minimal; provider detail requires a team key.
- **SSRF guard.** Gemini/Groq endpoints are fixed official hosts in code
  (no base-URL env); OpenAI/Anthropic base URLs must be https on the official
  host (custom proxies need `ALLOW_CUSTOM_PROVIDER_URLS=true`), plain http is
  localhost-only, credentials/query/cloud-metadata hosts are rejected, model
  ids are charset-validated, and redirects are never followed.
- **No error leakage.** Provider error bodies are dropped entirely — never
  returned to clients/traces and never logged (they can echo keys); only a
  sanitised status is recorded. Unexpected exceptions are likewise sanitised;
  500s are generic with a request ID. Structured JSON logs never contain
  prompts or keys; Redis errors log only the exception type (URLs can carry
  passwords).
- **Input limits.** 64 KiB body cap (413), ≤20 messages, ≤20k total content
  chars, known-provider allowlist, duplicate chain entries collapsed,
  unknown fields rejected, `max_tokens` capped, token estimation that a
  no-space payload cannot game, failed-auth throttling per IP.
- **Browser surface.** CSP + `nosniff` + frame-deny + referrer/permissions
  headers on every response, `no-store` on API/metrics, CORS off unless an
  explicit origin allowlist is configured, and all server/provider text is
  rendered as React text nodes, never `innerHTML` (XSS); CSP allows
  same-origin scripts only, no inline script.
- **Resilience.** Half-open circuit admits exactly one probe (no thundering
  herd), only retryable errors (network/408/429/5xx) are retried with full
  jitter, malformed/oversized provider responses fall back instead of 500ing,
  SQLite runs WAL + busy-timeout, and `Idempotency-Key` replays a stored
  response instead of double-spending (409 on payload mismatch).
- **Docker.** Non-root, read-only rootfs, `cap_drop: ALL`,
  `no-new-privileges`, memory/PID limits, pinned images/dependencies,
  localhost-only port bindings, and Grafana requires an admin password
  from the environment (no default).

## Tests

```bash
pip install -r requirements-dev.txt
pytest -q        # 61 tests, all offline (Mock + mocked-httpx Gemini/Groq)
```

Coverage: Gemini/Groq request shape, auth headers, response/usage parsing and
key-leak-free errors (mocked httpx), Gemini→Groq and malformed-response fallback,
default chain order with unconfigured providers skipped, auth (missing/wrong/Bearer),
deterministic mock routing, cost accounting and
usage accumulation, budget `402`, token-bucket `429` + `Retry-After`, fallback rerouting
with trace assertions, retries-before-fallback, all-providers-down `502`, circuit breaker
open → fail-fast → half-open recovery, unknown-provider skip, and Prometheus exposition
format/counters.

## Project layout

```
app/
  main.py        FastAPI app factory + endpoints (auth → limit → budget → route)
  gateway.py     Routing core: chain walk, retries/backoff, fallback, trace
  providers.py   Gemini / Groq / OpenAI / Anthropic / Ollama / Mock adapters + pricing estimates
  circuit.py     Per-provider circuit breaker (closed/open/half-open)
  ratelimit.py   Token bucket: in-memory + optional Redis (Lua)
  db.py          SQLite: teams (hashed keys, budgets) + request log
  metrics.py     Prometheus text exposition
  telemetry.py   Optional OpenTelemetry span hook (no-op without the SDK)
  config.py      Env-driven settings + seeded demo teams
frontend/             React dashboard from Muse Ant Design template (MIT)
  src/components/     template layout (Main/Sidenav/Header/Footer) + ApexCharts
  src/pages/          Home (dashboard) · Tables (providers) · Billing (budgets)
  dist/               built assets served by FastAPI (npm run build)
tests/           pytest suite (61 tests)
monitoring/prometheus.yml
Dockerfile · docker-compose.yml · render.yaml · .env.example
```

## Honest limitations

- **Mock is the default.** Without provider keys, answers are deterministic demo text —
  the *infrastructure* (routing, limits, budgets, accounting) is real; the model isn't.
- **Costs are estimates.** The pricing table in `app/providers.py` is approximate and
  token counts fall back to a word-based estimate when a provider omits usage. Treat
  accounting as budgeting signal, not billing truth.
- **Single-node persistence.** SQLite + in-memory breakers suit one instance; horizontal
  scaling needs the Redis bucket (included) plus a shared DB and shared breaker state.
- **No streaming.** Responses are single JSON payloads; SSE token streaming is the
  natural next step (and complicates mid-stream fallback — a good interview topic).
- **Demo keys are public.** They exist so the project runs instantly; override every
  `TEAM_*_KEY` and set `ALLOW_SIMULATED_FAILURES=false` before exposing this anywhere.
- Grafana ships without a prebuilt dashboard; point it at Prometheus and graph
  `gateway_requests_total`, `gateway_cost_usd_total`, `gateway_circuit_state`.

## Resume bullets

- Built an LLM gateway (FastAPI) routing chat traffic across Gemini, Groq, OpenAI,
  Anthropic, Ollama and a deterministic mock provider with ordered fallback, retries
  with exponential backoff,
  and per-provider circuit breakers — every request returns an auditable routing trace.
- Implemented per-team API-key auth (SHA-256 hashed, constant-time compare), token-bucket
  rate limiting (in-memory + optional Redis/Lua for shared limits), and pre-spend USD/token
  budget gates returning 401/429/402 with correct semantics.
- Added cost/latency/token accounting persisted in SQLite, a `/v1/usage` API, and
  hand-rolled Prometheus metrics (`/metrics`) wired to Prometheus/Grafana via Docker Compose.
- Shipped a React + Ant Design dashboard (built from the Creative Tim Muse template,
  adapted dark) with simulation + live modes visualising failover, budgets and rate
  limits; verified behaviour with a 61-test offline pytest suite including security
  regression tests (budget-race, SSRF config, error-leak, XSS).

## Interview talking points

1. **Why a gateway at all?** Keys, budgets, limits and failover are cross-cutting; one
   choke point beats N services each re-implementing them badly.
2. **Retry vs fallback vs circuit breaker** — retries absorb blips, fallback absorbs
   outages, the breaker stops you paying latency to a dead provider. Why count one
   breaker failure per request rather than per attempt?
3. **Budget estimation trade-off** — worst-case pre-check can reject requests that would
   have fit; the alternative (post-hoc) can overspend. Which matters more depends on
   whether the budget is a hard cap or a soft alert.
4. **Token bucket vs fixed window** — burst tolerance and smooth refill; why the Redis
   version needs an atomic Lua script (read-modify-write races across replicas).
5. **What breaks at scale** — SQLite write contention, in-process breaker state,
   non-streaming responses; the migration path for each.
6. **Streaming fallback problem** — once tokens have streamed to the client, a mid-stream
   provider death can't transparently reroute; options: buffer-first-token, resume
   prompts, or surface the failure.
