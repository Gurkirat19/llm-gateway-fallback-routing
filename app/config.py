"""Environment-driven settings. No secrets live in code: provider keys and
team keys are read from the environment, with documented local-demo defaults
only for the seeded teams (see README).

Production fail-closed: with APP_ENV=production the app refuses to start if
demo team keys are still in use, simulated failures are enabled, team keys
are weak, or /metrics has no token. Provider base URLs are validated against
SSRF (https + official host for Gemini/Groq/OpenAI/Anthropic unless explicitly
opted in; Gemini/Groq endpoints are fixed in providers.py, no base-URL env;
no userinfo/query/fragment anywhere; cloud-metadata hosts always blocked).
"""
from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from urllib.parse import urlparse

KNOWN_PROVIDERS = ("gemini", "groq", "openai", "anthropic", "ollama", "mock")
DEFAULT_CHAIN = list(KNOWN_PROVIDERS)
DEMO_KEYS = {"gw-platform-demo-key", "gw-product-demo-key",
             "gw-research-demo-key", "gw-tiny-demo-key"}
_OFFICIAL_HOSTS = {"gemini": "generativelanguage.googleapis.com",
                   "groq": "api.groq.com",
                   "openai": "api.openai.com",
                   "anthropic": "api.anthropic.com"}
# Model ids go into the Gemini URL path / Groq JSON body: keep them to a
# plain identifier charset so a typo'd env cannot reshape the request.
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._/-]{0,99}$")
_BLOCKED_HOSTS = {"169.254.169.254", "metadata.google.internal", "metadata"}


def _bool(name: str, default: bool) -> bool:
    v = os.getenv(name)
    return default if v is None else v.strip().lower() in {"1", "true", "yes", "on"}


def _num(name: str, default, cast):
    raw = os.getenv(name)
    if raw is None or raw == "":
        return default
    try:
        return cast(raw)
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} must be a number, got {raw!r}") from exc


def validate_provider_url(provider: str, url: str | None,
                          allow_custom: bool = False) -> str | None:
    """Reject SSRF-prone provider base URLs. Env-only, but a typo'd or
    attacker-influenced env must not turn the gateway into an SSRF proxy
    that also sends it the provider API key."""
    if not url:
        return None
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ValueError(f"{provider} base URL must be an http(s) URL: {url!r}")
    if parsed.username or parsed.password or parsed.query or parsed.fragment:
        raise ValueError(f"{provider} base URL must not contain credentials, "
                         "query or fragment")
    host = parsed.hostname.lower()
    if host in _BLOCKED_HOSTS or host.startswith("169.254."):
        raise ValueError(f"{provider} base URL host is blocked: {host}")
    if provider in _OFFICIAL_HOSTS and not allow_custom:
        if parsed.scheme != "https" or host != _OFFICIAL_HOSTS[provider]:
            raise ValueError(
                f"{provider} base URL must be https://{_OFFICIAL_HOSTS[provider]} "
                "(set ALLOW_CUSTOM_PROVIDER_URLS=true for a proxy/Azure endpoint)")
    elif parsed.scheme == "http" and host not in {"localhost", "127.0.0.1", "::1"} \
            and not allow_custom:
        raise ValueError(f"{provider} base URL over plain http is only allowed "
                         "for localhost (set ALLOW_CUSTOM_PROVIDER_URLS=true "
                         "to override)")
    return url.strip().rstrip("/")


@dataclass
class TeamSeed:
    team_id: str
    name: str
    api_key: str
    budget_usd: float
    token_budget: int
    rate_capacity: float      # token-bucket burst size
    rate_refill_per_sec: float


@dataclass
class Settings:
    db_path: str = "gateway.db"
    environment: str = "development"     # development | production
    provider_chain: list[str] = field(
        default_factory=lambda: list(DEFAULT_CHAIN))
    max_retries: int = 1                 # extra attempts per provider
    retry_base_delay_s: float = 0.05     # exponential backoff base
    provider_timeout_s: float = 30.0
    circuit_failure_threshold: int = 3
    circuit_reset_timeout_s: float = 30.0
    allow_simulated_failures: bool = True  # demo toggle; forced off in prod
    allow_custom_provider_urls: bool = False
    metrics_token: str | None = None     # required in production
    cors_origins: list[str] = field(default_factory=list)  # empty = no CORS
    max_body_bytes: int = 65_536
    redis_url: str | None = None
    otel_enabled: bool = False
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-2.0-flash"
    groq_api_key: str | None = None
    groq_model: str = "llama-3.3-70b-versatile"
    openai_api_key: str | None = None
    openai_model: str = "gpt-4o-mini"
    openai_base_url: str = "https://api.openai.com/v1"
    anthropic_api_key: str | None = None
    anthropic_model: str = "claude-sonnet-4-5"
    anthropic_base_url: str = "https://api.anthropic.com/v1"
    ollama_base_url: str | None = None   # e.g. http://localhost:11434
    ollama_model: str = "llama3.1"
    teams: list[TeamSeed] = field(default_factory=list)

    @property
    def production(self) -> bool:
        return self.environment.strip().lower() == "production"

    def __post_init__(self) -> None:
        chain: list[str] = []
        for name in self.provider_chain:
            name = name.strip().lower()
            if name not in KNOWN_PROVIDERS:
                raise ValueError(f"unknown provider in chain: {name!r} "
                                 f"(known: {', '.join(KNOWN_PROVIDERS)})")
            if name not in chain:
                chain.append(name)
        if not chain:
            raise ValueError("provider chain must not be empty")
        self.provider_chain = chain
        if not 0 <= self.max_retries <= 3:
            raise ValueError("MAX_RETRIES must be between 0 and 3")
        if not 0 < self.provider_timeout_s <= 120:
            raise ValueError("PROVIDER_TIMEOUT_S must be in (0, 120]")
        if not 0 <= self.retry_base_delay_s <= 5:
            raise ValueError("RETRY_BASE_DELAY_S must be in [0, 5]")
        if self.circuit_failure_threshold < 1 or self.circuit_reset_timeout_s <= 0:
            raise ValueError("circuit breaker threshold/timeout must be positive")
        if not 1_024 <= self.max_body_bytes <= 1_048_576:
            raise ValueError("MAX_BODY_BYTES must be in [1024, 1048576]")
        for origin in self.cors_origins:
            if origin == "*" or not origin.startswith(("http://", "https://")):
                raise ValueError(f"CORS origin must be an explicit http(s) "
                                 f"origin, not {origin!r}")
        for field_name in ("gemini_model", "groq_model"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not _MODEL_RE.match(value) \
                    or ".." in value or "//" in value:
                raise ValueError(f"{field_name} must be a plain model id, "
                                 f"got {value!r}")
        self.openai_base_url = validate_provider_url(
            "openai", self.openai_base_url, self.allow_custom_provider_urls)
        self.anthropic_base_url = validate_provider_url(
            "anthropic", self.anthropic_base_url, self.allow_custom_provider_urls)
        self.ollama_base_url = validate_provider_url(
            "ollama", self.ollama_base_url, self.allow_custom_provider_urls)

    def validate_for_startup(self) -> None:
        """Fail closed in production; warn-worthy demo state is an error."""
        keys = [t.api_key for t in self.teams]
        if len(set(keys)) != len(keys):
            raise ValueError("team API keys must be unique")
        if not self.production:
            return
        problems = []
        if any(k in DEMO_KEYS for k in keys):
            problems.append("demo team keys still in use "
                            "(set TEAM_*_KEY to strong random values)")
        if any(len(k) < 20 for k in keys):
            problems.append("team API keys must be at least 20 characters")
        if self.allow_simulated_failures:
            problems.append("ALLOW_SIMULATED_FAILURES must be false")
        if not self.metrics_token or len(self.metrics_token) < 20:
            problems.append("METRICS_TOKEN (20+ chars) is required so "
                            "/metrics is not public")
        if problems:
            raise ValueError("APP_ENV=production refuses to start: "
                             + "; ".join(problems))

    @classmethod
    def from_env(cls) -> "Settings":
        env = os.getenv("APP_ENV", "development").strip().lower()
        chain = [p.strip() for p in os.getenv(
            "PROVIDER_CHAIN", ",".join(DEFAULT_CHAIN)).split(",") if p.strip()]
        cors = [o.strip() for o in os.getenv("CORS_ORIGINS", "").split(",") if o.strip()]
        return cls(
            db_path=os.getenv("GATEWAY_DB_PATH", "gateway.db"),
            environment=env,
            provider_chain=chain,
            max_retries=_num("MAX_RETRIES", 1, int),
            retry_base_delay_s=_num("RETRY_BASE_DELAY_S", 0.05, float),
            provider_timeout_s=_num("PROVIDER_TIMEOUT_S", 30.0, float),
            circuit_failure_threshold=_num("CIRCUIT_FAILURE_THRESHOLD", 3, int),
            circuit_reset_timeout_s=_num("CIRCUIT_RESET_TIMEOUT_S", 30.0, float),
            allow_simulated_failures=_bool("ALLOW_SIMULATED_FAILURES",
                                           env != "production"),
            allow_custom_provider_urls=_bool("ALLOW_CUSTOM_PROVIDER_URLS", False),
            metrics_token=os.getenv("METRICS_TOKEN") or None,
            cors_origins=cors,
            max_body_bytes=_num("MAX_BODY_BYTES", 65_536, int),
            redis_url=os.getenv("REDIS_URL") or None,
            otel_enabled=_bool("OTEL_ENABLED", False),
            gemini_api_key=os.getenv("GEMINI_API_KEY") or None,
            gemini_model=os.getenv("GEMINI_MODEL", "gemini-2.0-flash"),
            groq_api_key=os.getenv("GROQ_API_KEY") or None,
            groq_model=os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile"),
            openai_api_key=os.getenv("OPENAI_API_KEY") or None,
            openai_model=os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            openai_base_url=os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            anthropic_api_key=os.getenv("ANTHROPIC_API_KEY") or None,
            anthropic_model=os.getenv("ANTHROPIC_MODEL", "claude-sonnet-4-5"),
            anthropic_base_url=os.getenv("ANTHROPIC_BASE_URL",
                                         "https://api.anthropic.com/v1"),
            ollama_base_url=os.getenv("OLLAMA_BASE_URL") or None,
            ollama_model=os.getenv("OLLAMA_MODEL", "llama3.1"),
            teams=default_teams(),
        )


def default_teams() -> list[TeamSeed]:
    """Seeded demo teams. Keys overridable via env, documented in README for
    local use only; only SHA-256 hashes persisted. APP_ENV=production
    refuses to start while any demo key remains."""
    return [
        TeamSeed("platform", "Platform Team",
                 os.getenv("TEAM_PLATFORM_KEY", "gw-platform-demo-key"),
                 budget_usd=5.00, token_budget=200_000,
                 rate_capacity=10, rate_refill_per_sec=10 / 60),
        TeamSeed("product", "Product Team",
                 os.getenv("TEAM_PRODUCT_KEY", "gw-product-demo-key"),
                 budget_usd=2.00, token_budget=80_000,
                 rate_capacity=6, rate_refill_per_sec=6 / 60),
        TeamSeed("research", "Research Team",
                 os.getenv("TEAM_RESEARCH_KEY", "gw-research-demo-key"),
                 budget_usd=1.00, token_budget=40_000,
                 rate_capacity=4, rate_refill_per_sec=4 / 60),
        TeamSeed("tiny", "Tiny Budget (demo)",
                 os.getenv("TEAM_TINY_KEY", "gw-tiny-demo-key"),
                 budget_usd=0.000001, token_budget=10,
                 rate_capacity=10, rate_refill_per_sec=10 / 60),
    ]
