// Gateway domain logic ported from the previous single-file frontend:
// provider chain, seeded demo teams, simulation engine mirroring
// app/gateway.py (retries, circuit breaker, budgets, token bucket),
// and the live API client. All rendering is React text nodes — provider /
// server strings are never injected as HTML.
// Order = default backend chain: Gemini -> Groq -> OpenAI -> Anthropic
// -> Ollama (only if configured) -> Mock. Prices are per-1K-token
// estimates mirroring app/providers.py, for budgeting display only.
export const PROVIDERS = [
  { name: "gemini", label: "Gemini", model: "gemini-2.0-flash", price: [0.0001, 0.0004], baseMs: 520 },
  { name: "groq", label: "Groq", model: "llama-3.3-70b-versatile", price: [0.00059, 0.00079], baseMs: 380 },
  { name: "openai", label: "OpenAI", model: "gpt-4o-mini", price: [0.00015, 0.0006], baseMs: 640 },
  { name: "anthropic", label: "Anthropic", model: "claude-sonnet", price: [0.003, 0.015], baseMs: 820 },
  { name: "ollama", label: "Ollama", model: "llama3.1 · local", price: [0, 0], baseMs: 430 },
  { name: "mock", label: "Mock", model: "mock-1 · offline", price: [0.001, 0.002], baseMs: 35 },
];

export const TEAMS = {
  platform: { label: "Platform", key: "gw-platform-demo-key", budget: 5.0, tokenBudget: 200000, cap: 10, refillMin: 10 },
  product: { label: "Product", key: "gw-product-demo-key", budget: 2.0, tokenBudget: 80000, cap: 6, refillMin: 6 },
  research: { label: "Research", key: "gw-research-demo-key", budget: 1.0, tokenBudget: 40000, cap: 4, refillMin: 4 },
  tiny: { label: "Tiny $", key: "gw-tiny-demo-key", budget: 0.000001, tokenBudget: 10, cap: 10, refillMin: 10 },
};

export const money = (v) => "$" + Number(v || 0).toFixed(Math.abs(v) < 0.01 ? 6 : 4);
const estTokens = (s) => Math.max(1, Math.ceil(s.trim().split(/\s+/).filter(Boolean).length * 1.33));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

export function initialState() {
  const spent = {}, tokens = {}, bucket = {};
  for (const t in TEAMS) {
    spent[t] = 0;
    tokens[t] = 0;
    bucket[t] = TEAMS[t].cap;
  }
  return {
    spent, tokens, bucket,
    requests: 0, fallbacks: 0, totalSpent: 0,
    costByProvider: {}, latencies: [],
    circuitFails: {}, circuitOpenUntil: {},
  };
}

// Simulation: virtualises all six providers so failover is visible offline.
export async function simulate(state, teamId, down, nokey, prompt, onTrace) {
  const t = TEAMS[teamId];
  const trace = [];
  if (state.bucket[teamId] < 1)
    return { error: 429, detail: `rate limit exceeded for ${teamId} — token bucket empty, retry after refill`, trace };
  state.bucket[teamId] -= 1;
  const pt = estTokens(prompt), maxOut = 256;
  const first = PROVIDERS.find((p) => !nokey.has(p.name)) || PROVIDERS.find((p) => p.name === "mock");
  const estimate = (pt * first.price[0] + maxOut * first.price[1]) / 1000;
  if (state.spent[teamId] + estimate > t.budget || state.tokens[teamId] >= t.tokenBudget)
    return { error: 402, detail: `team budget exceeded — spent ${money(state.spent[teamId])} of $${t.budget.toFixed(2)}`, trace };
  let rerouted = false;
  for (const p of PROVIDERS) {
    if (nokey.has(p.name)) {
      trace.push({ provider: p.name, status: "skipped_not_configured", detail: "no API key in environment" });
      onTrace([...trace]);
      continue;
    }
    if (Date.now() < (state.circuitOpenUntil[p.name] || 0)) {
      trace.push({ provider: p.name, status: "circuit_open", detail: "failing fast, cooling down" });
      rerouted = true;
      onTrace([...trace]);
      continue;
    }
    let ok = false;
    for (let attempt = 1; attempt <= 2; attempt++) {
      await sleep(260);
      if (down.has(p.name)) {
        trace.push({ provider: p.name, status: "failed", attempt, latency_ms: Math.round(p.baseMs * 0.4), error: "simulated failure (demo toggle) 503" });
        onTrace([...trace]);
        if (attempt === 1) await sleep(200);
      } else {
        ok = true;
        break;
      }
    }
    if (!ok) {
      state.circuitFails[p.name] = (state.circuitFails[p.name] || 0) + 1;
      if (state.circuitFails[p.name] >= 3) state.circuitOpenUntil[p.name] = Date.now() + 30000;
      trace.push({ provider: p.name, status: "exhausted", detail: "falling back after retries" });
      rerouted = true;
      onTrace([...trace]);
      continue;
    }
    state.circuitFails[p.name] = 0;
    const latency = Math.round(p.baseMs + Math.random() * p.baseMs * 0.35);
    const content =
      p.name === "mock"
        ? `[mock-1] Deterministic demo response to: "${prompt.slice(0, 110)}" — set a provider key to route to a real model.`
        : `[${p.model} · simulated] Fallback routing means one provider outage never becomes your outage: the gateway retries, reroutes, and keeps budgets and rate limits enforced on every hop.`;
    const ct = estTokens(content);
    const cost = (pt * p.price[0] + ct * p.price[1]) / 1000;
    trace.push({ provider: p.name, status: "success", attempt: 1, latency_ms: latency });
    onTrace([...trace]);
    return {
      provider: p.name, model: p.model, content,
      prompt_tokens: pt, completion_tokens: ct,
      cost_usd: cost, latency_ms: latency, fallback_used: rerouted, trace,
    };
  }
  return { error: 502, detail: "all providers failed — revive one in Providers", trace };
}

// Live API: real FastAPI backend with the demo team keys.
export async function liveChat(state, teamId, down, prompt) {
  const t = TEAMS[teamId];
  let res, data;
  try {
    res = await fetch("/v1/chat", {
      method: "POST",
      headers: { "Content-Type": "application/json", "X-API-Key": t.key },
      body: JSON.stringify({ prompt, providers: PROVIDERS.map((p) => p.name), simulate_failure: [...down] }),
    });
    data = await res.json();
  } catch {
    return { error: 0, detail: "Live API unreachable — start the backend (uvicorn app.main:app) or use Simulation mode.", trace: [] };
  }
  if (!res.ok)
    return { error: res.status, detail: data.detail || res.statusText, trace: data.trace || [] };
  try {
    const u = await (await fetch("/v1/usage", { headers: { "X-API-Key": t.key } })).json();
    state.spent[teamId] = u.spent_usd;
    state.tokens[teamId] = u.tokens_used;
    state.bucket[teamId] = u.rate_limit.tokens_available;
  } catch { /* meters keep last known values */ }
  return {
    provider: data.provider, model: data.model, content: data.content,
    prompt_tokens: data.usage.prompt_tokens, completion_tokens: data.usage.completion_tokens,
    cost_usd: data.cost_usd, latency_ms: data.latency_ms,
    fallback_used: data.fallback_used, trace: data.trace,
  };
}

export async function fetchProviders(teamId) {
  const res = await fetch("/v1/providers", { headers: { "X-API-Key": TEAMS[teamId].key } });
  if (!res.ok) throw new Error("providers fetch failed");
  return res.json();
}
