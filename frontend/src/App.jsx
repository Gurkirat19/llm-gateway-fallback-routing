import { useEffect, useRef, useState } from "react";
import Main from "./components/layout/Main";
import Home from "./pages/Home";
import Tables from "./pages/Tables";
import Billing from "./pages/Billing";
import { TEAMS, initialState, simulate, liveChat, fetchProviders } from "./gateway";

export default function App() {
  const [view, setView] = useState("dashboard");
  const [mode, setMode] = useState("sim");
  const [modeNote, setModeNote] = useState("Simulation: all four providers virtual, failover fully visible offline.");
  const [team, setTeam] = useState("platform");
  const [prompt, setPrompt] = useState("Explain token buckets in one line, then route around a provider outage.");
  const [sending, setSending] = useState(false);
  const [result, setResult] = useState(null);
  const [trace, setTrace] = useState([]);
  const [search, setSearch] = useState("");
  const [down, setDown] = useState(new Set());
  const [nokey, setNokey] = useState(new Set());
  const [, setTick] = useState(0);
  const stateRef = useRef(initialState());
  const state = stateRef.current;
  const bump = () => setTick((n) => n + 1);

  // Token-bucket refill (mirrors backend refill rates)
  useEffect(() => {
    const id = setInterval(() => {
      for (const t in TEAMS)
        state.bucket[t] = Math.min(TEAMS[t].cap, state.bucket[t] + (TEAMS[t].refillMin / 60) * 0.5);
      bump();
    }, 500);
    return () => clearInterval(id);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  async function onMode(next) {
    if (next === "sim") {
      setMode("sim");
      setNokey(new Set());
      setModeNote("Simulation: all four providers are virtual, so failover is fully visible offline. Logic mirrors the FastAPI backend.");
      return;
    }
    try {
      const h = await fetchProviders(team);
      setNokey(new Set(h.providers.filter((v) => !v.configured).map((v) => v.name)));
      setMode("live");
      setModeNote(`Live API: real FastAPI backend · rate-limit backend ${h.rate_limit_backend} · unconfigured providers are skipped.`);
    } catch {
      setMode("sim");
      setModeNote("Live API unreachable (backend not running) — staying in Simulation. Start it with uvicorn app.main:app --reload.");
    }
  }

  // Auto-detect: served with real keys -> Live; keyless/file -> Simulation
  useEffect(() => {
    if (!window.location.protocol.startsWith("http")) return;
    fetchProviders("platform")
      .then((h) => {
        const configured = h.providers.filter((v) => v.configured).length;
        if (configured > 1) {
          setNokey(new Set(h.providers.filter((v) => !v.configured).map((v) => v.name)));
          setMode("live");
          setModeNote("Live API: served by FastAPI with real provider keys configured.");
        } else {
          setModeNote("Simulation (backend reachable, but only Mock needs no key — simulation virtualises all four so failover is visible). Switch to Live API for the real path.");
        }
      })
      .catch(() => {});
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  function onToggleProvider(name) {
    if (nokey.has(name)) return;
    setDown((prev) => {
      const next = new Set(prev);
      if (next.has(name)) {
        next.delete(name);
        state.circuitFails[name] = 0;
        delete state.circuitOpenUntil[name];
      } else next.add(name);
      return next;
    });
  }

  async function onSend() {
    const text = prompt.trim();
    if (!text || sending) return;
    setSending(true);
    setResult(null);
    setTrace([]);
    const r =
      mode === "live"
        ? await liveChat(state, team, down, text)
        : await simulate(state, team, down, nokey, text, setTrace);
    state.requests += 1;
    if (!r.error) {
      if (r.fallback_used) state.fallbacks += 1;
      if (mode === "sim") {
        state.spent[team] += r.cost_usd;
        state.tokens[team] += r.prompt_tokens + r.completion_tokens;
      }
      state.totalSpent += r.cost_usd;
      state.costByProvider[r.provider] = (state.costByProvider[r.provider] || 0) + r.cost_usd;
      state.latencies.push(r.latency_ms);
    }
    if (r.trace && r.trace.length) setTrace(r.trace);
    setResult(r);
    setSending(false);
    bump();
  }

  const g = {
    state, mode, modeNote, team, prompt, sending, result, trace, search, down, nokey,
    onMode, onTeam: setTeam, onPrompt: setPrompt, onSend, onToggleProvider,
  };

  return (
    <Main
      view={view}
      onView={setView}
      mode={mode}
      onMode={onMode}
      fallbacks={state.fallbacks}
      search={search}
      onSearch={setSearch}
    >
      {view === "dashboard" && <Home g={g} />}
      {view === "providers" && <Tables g={g} />}
      {view === "billing" && <Billing g={g} />}
    </Main>
  );
}
