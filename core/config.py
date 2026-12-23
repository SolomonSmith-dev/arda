from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

Tier = Literal["orchestrator", "executor", "retriever", "specialist"]
Provider = Literal["anthropic", "mock", "none"]

# Reported by ``/agents/health`` for tiers that make no LLM call.
NO_MODEL = "none"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Auth
    arda_api_key: str
    arda_commit: str = "unknown"

    # LLM providers. Anthropic is the sole provider after Phase 3:
    # Sauron (Opus, orchestrator), Finrod (Haiku, retriever), and
    # Tom Bombadil (Haiku, specialist) all call it through the
    # `anthropic` SDK directly. Set USE_MOCK_LLM=false + this key to
    # run for real.
    anthropic_api_key: str = ""

    # Dev mode -- mock all LLM calls
    use_mock_llm: bool = True

    # Mock embedder (skips torch + sentence-transformers download).
    # Defaults to mirroring use_mock_llm so dev stays zero-cost; set
    # USE_MOCK_EMBEDDER=true explicitly on weak hosts to keep real
    # Anthropic LLM calls while avoiding the ~1GB torch footprint.
    use_mock_embedder: bool | None = None
    embedding_model_path: str = ""

    # Model overrides per tier
    orchestrator_model: str = "claude-opus-5"
    # Finrod (retriever) does grounded RAG synthesis -- Haiku is the
    # right tier: fast and cheap, called via LlamaIndex's Anthropic LLM.
    retriever_model: str = "claude-haiku-4-5-20251001"
    # Tom Bombadil (specialist) conversational chat -- Haiku via the
    # anthropic SDK directly. Cheaper than Opus, fast enough for a
    # Discord round-trip.
    specialist_model: str = "claude-haiku-4-5-20251001"

    # Judge layer (core/judge.py). Off by default and always skipped in mock mode,
    # so dev runs cost nothing. judge_base_url points the client at a LiteLLM proxy
    # (litellm/config.yaml); with it set, use JUDGE_MODEL=arda-judge.
    judge_enabled: bool = False
    judge_model: str = "claude-haiku-5-5"
    judge_base_url: str = ""
    lessons_path: str = "memory/lessons.md"

    # Sauron LangGraph checkpointer (SQLite path; relative to cwd)
    checkpointer_db_path: str = ".arda/checkpoints.sqlite"

    # Finrod on-disk index (SimpleVectorStore + docstore), used when
    # Milvus is not in play. Off on the mock path, like the checkpointer.
    # Each process that owns a Finrod needs its own dir (see compose).
    finrod_persist_dir: str = ".arda/finrod"

    # Redis
    redis_host: str = "localhost"
    redis_port: int = 6379
    redis_db: int = 0

    # Milvus
    milvus_host: str = "localhost"
    milvus_port: int = 19530

    # Discord / TMDB
    discord_token: str = ""
    tmdb_api_key: str = ""

    # Telegram (Gwaihir bot). Comma-separated allowlist of chat IDs;
    # any inbound update from a chat not in this list is silently dropped,
    # and an empty list drops every update (fail closed).
    telegram_bot_token: str = ""
    telegram_allowed_chat_ids: str = ""

    # GitHub (Earendil GitHub audit tool)
    github_token: str = ""
    github_username: str = "SolomonSmith-dev"

    # Base URL of the unified ARDA API. The MCP server (mcp_server/server.py)
    # talks to it over HTTP; agents and routes share the same key in
    # `arda_api_key` for the `x-api-key` header.
    arda_api_url: str = "http://localhost:5000"

    # Galadriel worker calls the API back via this URL. Defaults to the
    # docker-compose service name; set INTERNAL_API_URL=http://localhost:5000
    # for local dev outside compose.
    internal_api_url: str = "http://api:5000"

    # Earendil runs only allowlisted commands (core/shell_policy.py). Set true on a
    # private, trusted host to run any command, as before the allowlist existed.
    earendil_allow_any_command: bool = False
    # Comma-separated absolute directories that `ls <path>` / `ls -la <path>` may list.
    # Empty (the default) allows no path form at all.
    earendil_ls_roots: str = ""

    # Public demo mode. Disables every path to shell execution, serves the web
    # page at /, and rate-limits it. Off by default; see docs/deploy-demo.md.
    demo_mode: bool = False
    demo_rate_limit_per_ip: int = 10  # requests per rolling hour, per client IP
    demo_daily_token_cap: int = 150_000  # input+output tokens per UTC day, all clients
    demo_max_message_chars: int = 500
    # Behind a Cloudflare Tunnel the client IP arrives in CF-Connecting-IP. Only trust
    # it when the API port is reachable solely through the tunnel (loopback bind).
    demo_trust_cf_header: bool = False
    demo_corpus_dir: str = "evals/retrieval/corpus"

    # Sentry (core/sentry.py). Empty DSN means Sentry never starts. The
    # environment defaults to "production" for a live or demo process and
    # "development" for the mock path.
    sentry_dsn: str = ""
    sentry_environment: str = ""

    # Logging
    log_level: str = "INFO"
    log_format: Literal["json", "console"] = "json"

    @property
    def telegram_chat_allowlist(self) -> frozenset[int]:
        raw = self.telegram_allowed_chat_ids.strip()
        if not raw:
            return frozenset()
        ids: set[int] = set()
        for part in raw.split(","):
            part = part.strip()
            if part:
                ids.add(int(part))
        return frozenset(ids)

    @property
    def earendil_ls_root_paths(self) -> tuple[Path, ...]:
        """Resolved absolute roots from EARENDIL_LS_ROOTS; relative entries are ignored."""
        parts = (p.strip() for p in self.earendil_ls_roots.split(","))
        return tuple(Path(p).resolve() for p in parts if p.startswith("/"))

    @property
    def mock_embedder_enabled(self) -> bool:
        if self.use_mock_embedder is None:
            return self.use_mock_llm
        return self.use_mock_embedder

    def model_for_tier(self, tier: Tier) -> str:
        return {
            "orchestrator": self.orchestrator_model,
            # Earendil plans with regex and shells out; there is no model
            # to name and nothing for an operator to override.
            "executor": NO_MODEL,
            "retriever": self.retriever_model,
            "specialist": self.specialist_model,
        }[tier]

    def provider_for_tier(self, tier: Tier) -> Provider:
        if self.use_mock_llm:
            return "mock"
        mapping: dict[Tier, Provider] = {
            "orchestrator": "anthropic",
            "executor": "none",
            "retriever": "anthropic",
            "specialist": "anthropic",
        }
        return mapping[tier]


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    # arda_api_key has no default by design (fail closed, #50). pydantic
    # populates it from the environment or .env at runtime, which mypy
    # cannot see, so it reads the call as missing a required argument.
    return Settings()  # type: ignore[call-arg]


settings = get_settings()
