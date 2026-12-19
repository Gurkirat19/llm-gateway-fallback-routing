"""SQLite persistence: teams (hashed keys, budgets), request log backing
usage accounting, atomic budget reservations, and idempotency records.

Budget safety: a request first RESERVES its worst-case cost/tokens inside
the same lock+transaction that checks spend, then settles (log + release
reservation atomically) or releases on failure. Concurrent requests can
therefore never overspend a team budget between check and log.
Stdlib sqlite3 only — zero extra deps.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import sqlite3
import threading
import time
import uuid
from datetime import datetime, timezone

from .config import TeamSeed

RESERVATION_TTL_S = 600        # orphaned reservations expire after 10 min
IDEMPOTENCY_TTL_S = 86_400     # replay window: 24 h


def hash_key(api_key: str) -> str:
    return hashlib.sha256(api_key.encode()).hexdigest()


class Database:
    def __init__(self, path: str):
        self.path = path
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(path, check_same_thread=False, timeout=10)
        self._conn.row_factory = sqlite3.Row
        with self._lock:
            # WAL + busy_timeout: concurrent writers wait instead of raising
            # "database is locked"; foreign keys actually enforced.
            self._conn.execute("PRAGMA journal_mode=WAL")
            self._conn.execute("PRAGMA busy_timeout=5000")
            self._conn.execute("PRAGMA foreign_keys=ON")
            self._conn.execute("PRAGMA synchronous=NORMAL")
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock, self._conn:
            self._conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS teams (
                    team_id TEXT PRIMARY KEY,
                    name TEXT NOT NULL,
                    api_key_hash TEXT NOT NULL,
                    budget_usd REAL NOT NULL,
                    token_budget INTEGER NOT NULL,
                    rate_capacity REAL NOT NULL,
                    rate_refill_per_sec REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS request_log (
                    id TEXT PRIMARY KEY,
                    team_id TEXT NOT NULL,
                    provider TEXT,
                    model TEXT,
                    prompt_tokens INTEGER NOT NULL DEFAULT 0,
                    completion_tokens INTEGER NOT NULL DEFAULT 0,
                    cost_usd REAL NOT NULL DEFAULT 0,
                    latency_ms REAL NOT NULL DEFAULT 0,
                    status TEXT NOT NULL,
                    fallback_used INTEGER NOT NULL DEFAULT 0,
                    trace_json TEXT NOT NULL DEFAULT '[]',
                    created_at TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_log_team ON request_log(team_id);
                CREATE TABLE IF NOT EXISTS budget_reservations (
                    id TEXT PRIMARY KEY,
                    team_id TEXT NOT NULL,
                    est_cost_usd REAL NOT NULL,
                    est_tokens INTEGER NOT NULL,
                    created_epoch REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_res_team
                    ON budget_reservations(team_id);
                CREATE TABLE IF NOT EXISTS idempotency_keys (
                    team_id TEXT NOT NULL,
                    idem_key TEXT NOT NULL,
                    payload_hash TEXT NOT NULL,
                    state TEXT NOT NULL DEFAULT 'pending',
                    response_json TEXT,
                    created_epoch REAL NOT NULL,
                    PRIMARY KEY (team_id, idem_key)
                );
                """
            )

    def ping(self) -> bool:
        try:
            with self._lock:
                self._conn.execute("SELECT 1").fetchone()
            return True
        except sqlite3.Error:
            return False

    def seed_teams(self, teams: list[TeamSeed]) -> None:
        with self._lock, self._conn:
            for t in teams:
                self._conn.execute(
                    """INSERT INTO teams VALUES (?,?,?,?,?,?,?)
                       ON CONFLICT(team_id) DO UPDATE SET
                         name=excluded.name, api_key_hash=excluded.api_key_hash,
                         budget_usd=excluded.budget_usd,
                         token_budget=excluded.token_budget,
                         rate_capacity=excluded.rate_capacity,
                         rate_refill_per_sec=excluded.rate_refill_per_sec""",
                    (t.team_id, t.name, hash_key(t.api_key), t.budget_usd,
                     t.token_budget, t.rate_capacity, t.rate_refill_per_sec),
                )

    def team_by_key(self, api_key: str) -> dict | None:
        digest = hash_key(api_key)
        with self._lock:
            rows = self._conn.execute("SELECT * FROM teams").fetchall()
        # Compare against EVERY stored hash without early exit, so response
        # timing does not reveal which team (if any) a key belongs to.
        match = None
        for row in rows:
            if hmac.compare_digest(row["api_key_hash"], digest):
                match = dict(row)
        return match

    def list_teams(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute("SELECT * FROM teams").fetchall()
        return [dict(r) for r in rows]

    # -- budget reservations -------------------------------------------------
    def try_reserve(self, team: dict, est_cost_usd: float,
                    est_tokens: int) -> str | None:
        """Atomically check budget (spent + reserved + estimate) and hold
        the estimate. Returns reservation id, or None if it would exceed
        the USD or token budget. This closes the check-then-spend race."""
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM budget_reservations WHERE created_epoch < ?",
                (now - RESERVATION_TTL_S,))
            spent = self._conn.execute(
                """SELECT COALESCE(SUM(cost_usd),0) AS c,
                          COALESCE(SUM(prompt_tokens+completion_tokens),0) AS t
                   FROM request_log WHERE team_id=? AND status='ok'""",
                (team["team_id"],)).fetchone()
            held = self._conn.execute(
                """SELECT COALESCE(SUM(est_cost_usd),0) AS c,
                          COALESCE(SUM(est_tokens),0) AS t
                   FROM budget_reservations WHERE team_id=?""",
                (team["team_id"],)).fetchone()
            if (spent["c"] + held["c"] + est_cost_usd > team["budget_usd"]
                    or spent["t"] + held["t"] + est_tokens > team["token_budget"]):
                return None
            res_id = uuid.uuid4().hex
            self._conn.execute(
                "INSERT INTO budget_reservations VALUES (?,?,?,?,?)",
                (res_id, team["team_id"], est_cost_usd, est_tokens, now))
            return res_id

    def release_reservation(self, res_id: str | None) -> None:
        if not res_id:
            return
        with self._lock, self._conn:
            self._conn.execute("DELETE FROM budget_reservations WHERE id=?",
                               (res_id,))

    def settle_reservation(self, res_id: str | None, **log_kwargs) -> None:
        """Log the completed request and drop its reservation atomically,
        so spend is never double-counted or lost between the two writes."""
        with self._lock, self._conn:
            self._insert_log(log_kwargs)
            if res_id:
                self._conn.execute(
                    "DELETE FROM budget_reservations WHERE id=?", (res_id,))

    # -- request log ----------------------------------------------------------
    def _insert_log(self, kw: dict) -> None:
        self._conn.execute(
            "INSERT INTO request_log VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (kw["req_id"], kw["team_id"], kw["provider"], kw["model"],
             kw["prompt_tokens"], kw["completion_tokens"], kw["cost_usd"],
             kw["latency_ms"], kw["status"], int(kw["fallback_used"]),
             json.dumps(kw["trace"]), datetime.now(timezone.utc).isoformat()),
        )

    def log_request(self, **kwargs) -> None:
        with self._lock, self._conn:
            self._insert_log(kwargs)

    def usage(self, team_id: str) -> dict:
        with self._lock:
            row = self._conn.execute(
                """SELECT COUNT(*) AS requests,
                          COALESCE(SUM(cost_usd),0) AS spent_usd,
                          COALESCE(SUM(prompt_tokens+completion_tokens),0) AS tokens,
                          COALESCE(SUM(fallback_used),0) AS fallbacks
                   FROM request_log WHERE team_id=? AND status='ok'""",
                (team_id,)).fetchone()
        return dict(row)

    def totals_by_provider(self) -> list[dict]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT provider, status, COUNT(*) AS n,
                          COALESCE(SUM(cost_usd),0) AS cost,
                          COALESCE(SUM(prompt_tokens),0) AS pt,
                          COALESCE(SUM(completion_tokens),0) AS ct
                   FROM request_log GROUP BY provider, status""").fetchall()
        return [dict(r) for r in rows]

    def recent(self, team_id: str, limit: int = 10) -> list[dict]:
        limit = max(1, min(int(limit), 100))
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, provider, model, prompt_tokens, completion_tokens,
                          cost_usd, latency_ms, status, fallback_used, created_at
                   FROM request_log WHERE team_id=? ORDER BY created_at DESC LIMIT ?""",
                (team_id, limit)).fetchall()
        return [dict(r) for r in rows]

    # -- idempotency ------------------------------------------------------------
    def claim_idempotency(self, team_id: str, idem_key: str,
                          payload_hash: str) -> tuple[str, dict | None]:
        """Returns ('claimed', None) for a new key, ('replay', response) for
        a completed identical request, ('conflict', None) if the key was
        used with a different payload, ('in_progress', None) if a duplicate
        is still running."""
        now = time.time()
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM idempotency_keys WHERE created_epoch < ?",
                (now - IDEMPOTENCY_TTL_S,))
            row = self._conn.execute(
                """SELECT payload_hash, state, response_json
                   FROM idempotency_keys WHERE team_id=? AND idem_key=?""",
                (team_id, idem_key)).fetchone()
            if row is None:
                self._conn.execute(
                    "INSERT INTO idempotency_keys VALUES (?,?,?,'pending',NULL,?)",
                    (team_id, idem_key, payload_hash, now))
                return "claimed", None
            if not hmac.compare_digest(row["payload_hash"], payload_hash):
                return "conflict", None
            if row["state"] == "done" and row["response_json"]:
                return "replay", json.loads(row["response_json"])
            return "in_progress", None

    def complete_idempotency(self, team_id: str, idem_key: str,
                             response: dict) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                """UPDATE idempotency_keys SET state='done', response_json=?
                   WHERE team_id=? AND idem_key=?""",
                (json.dumps(response), team_id, idem_key))

    def release_idempotency(self, team_id: str, idem_key: str) -> None:
        with self._lock, self._conn:
            self._conn.execute(
                "DELETE FROM idempotency_keys WHERE team_id=? AND idem_key=? "
                "AND state='pending'", (team_id, idem_key))
