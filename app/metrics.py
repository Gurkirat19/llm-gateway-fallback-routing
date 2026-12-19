"""Prometheus text-format exposition (no client library required).
Request/cost/token counters are derived from the SQLite request log so they
survive restarts; latency histogram + circuit gauges are in-process."""
from __future__ import annotations

import threading

BUCKETS = [5, 10, 25, 50, 100, 250, 500, 1000, 2500, 5000]


def _label(value) -> str:
    """Escape a Prometheus label value (quotes/backslash/newline) so a
    crafted provider/team name cannot break or inject exposition lines."""
    return (str(value).replace("\\", "\\\\").replace('"', '\\"')
            .replace("\n", "\\n"))


class Metrics:
    def __init__(self):
        self._lock = threading.Lock()
        self._latency_counts = [0] * (len(BUCKETS) + 1)
        self._latency_sum = 0.0
        self._latency_n = 0
        self.rejected = {"auth": 0, "budget": 0, "rate_limit": 0}

    def observe_latency(self, ms: float) -> None:
        with self._lock:
            self._latency_n += 1
            self._latency_sum += ms
            for i, b in enumerate(BUCKETS):
                if ms <= b:
                    self._latency_counts[i] += 1
                    break
            else:
                self._latency_counts[-1] += 1

    def reject(self, reason: str) -> None:
        with self._lock:
            self.rejected[reason] = self.rejected.get(reason, 0) + 1

    def render(self, db, breakers: dict, teams_usage: list[dict]) -> str:
        lines: list[str] = []

        def metric(name, help_text, mtype, samples):
            lines.append(f"# HELP {name} {help_text}")
            lines.append(f"# TYPE {name} {mtype}")
            lines.extend(samples)

        rows = db.totals_by_provider()
        metric("gateway_requests_total", "Chat requests by provider and status",
               "counter",
               [f'gateway_requests_total{{provider="{_label(r["provider"] or "none")}",'
                f'status="{_label(r["status"])}"}} {r["n"]}' for r in rows]
               or ['gateway_requests_total{provider="none",status="ok"} 0'])
        metric("gateway_cost_usd_total", "Estimated provider cost in USD",
               "counter",
               [f'gateway_cost_usd_total{{provider="{_label(r["provider"] or "none")}"}} '
                f'{r["cost"]:.6f}' for r in rows if r["status"] == "ok"])
        metric("gateway_tokens_total", "Tokens processed by direction", "counter",
               [s for r in rows if r["status"] == "ok" for s in (
                   f'gateway_tokens_total{{provider="{_label(r["provider"])}",direction="prompt"}} {r["pt"]}',
                   f'gateway_tokens_total{{provider="{_label(r["provider"])}",direction="completion"}} {r["ct"]}')])
        metric("gateway_rejected_total", "Requests rejected before routing",
               "counter",
               [f'gateway_rejected_total{{reason="{k}"}} {v}'
                for k, v in sorted(self.rejected.items())])
        with self._lock:
            counts, total, n = list(self._latency_counts), self._latency_sum, self._latency_n
        cumulative, samples = 0, []
        for i, b in enumerate(BUCKETS):
            cumulative += counts[i]
            samples.append(f'gateway_request_latency_ms_bucket{{le="{b}"}} {cumulative}')
        cumulative += counts[-1]
        samples.append(f'gateway_request_latency_ms_bucket{{le="+Inf"}} {cumulative}')
        samples.append(f"gateway_request_latency_ms_sum {total:.3f}")
        samples.append(f"gateway_request_latency_ms_count {n}")
        metric("gateway_request_latency_ms", "End-to-end gateway latency",
               "histogram", samples)
        state_val = {"closed": 0, "half_open": 1, "open": 2}
        metric("gateway_circuit_state", "0=closed 1=half_open 2=open", "gauge",
               [f'gateway_circuit_state{{provider="{_label(name)}"}} '
                f'{state_val[br.state.value]}' for name, br in breakers.items()])
        metric("gateway_team_budget_remaining_usd", "Remaining team budget",
               "gauge",
               [f'gateway_team_budget_remaining_usd{{team="{_label(u["team_id"])}"}} '
                f'{u["budget_remaining_usd"]:.6f}' for u in teams_usage])
        return "\n".join(lines) + "\n"
