# CLAUDE.md

Guidance for Claude Code working in this repo. Keep it accurate; update it when the architecture changes.

## What this is

ARDA — a multi-agent system behind one FastAPI entry point and one MCP surface. Tolkien-named agents, each a `BaseAgent` with an async `run(AgentTask) -> AgentResult` contract (`agents/base.py`, `core/models.py`).

## Commands

Dependencies are managed with **uv** (Python 3.12). The default install is slim — no torch/pymilvus.

- Install: `uv sync --extra dev`
- Test (full suite): `uv run pytest tests/ -q`
- Test (one area): `uv run pytest tests/sauron/ -q`
- Lint: `uv run ruff check .` (autofix: `--fix`)
- Type-check: `uv run mypy agents core` (pymilvus is `[full]`-only, so a missing-stub note there is expected on slim installs)
- Run the API: `uv run uvicorn api.main:app` (lifespan registers all agents on `app.state`)
- Heavy extras (real embeddings + Milvus): `uv sync --extra dev --extra full`

CI (`.github/workflows/ci.yml`) runs `ruff check .` + `pytest tests/ -q` on a slim install for every PR and push to `main`. Keep both green.

## Architecture

- **`agents/`** — one package per agent:
  - `sauron/` — orchestrator. A real LangGraph `StateGraph` (`graph.py`): `agent_step` calls Claude with the specialists exposed as native Anthropic tools (`tools.py`), `tool_dispatch` invokes the matching specialist's `BaseAgent.run`, looping until Claude stops emitting `tool_use`. Typed state in `state.py`; checkpointer gives `thread_id` cross-turn memory.
  - `earendil/` — executor. Shell tasks via a Redis queue + separate `worker.py`. Only commands in `core/shell_policy.py`'s allowlist run (exact match, argv, no shell); checked at enqueue and again in the worker. `EARENDIL_ALLOW_ANY_COMMAND=true` restores the old run-anything behaviour for a private host.
  - `finrod/` — retriever. LlamaIndex-backed RAG (`VectorStoreIndex` with `SimpleVectorStore` by default, `MilvusVectorStore` under `[full]`). LLM + embed model + vector store are constructor-injected; defaults use Anthropic Claude Haiku as the synthesis LLM and `MockEmbedding` (slim) / `HuggingFaceEmbedding` (`[full]`).
  - `tombombadil/` — Discord film-club specialist. Conversational chat via Anthropic Claude Haiku (`llm.py` builder); fact extractor + Finrod-backed long-term memory.
  - `rumil/` — GitHub activity chronicler. `github.py` fetches commits/PRs/streak (REST search + GraphQL calendar, token required), Haiku writes the summary, the snapshot is stored in the app's Finrod. Daily job seeded from the lifespan (`cron.py`), dispatched by Galadriel to `POST /agents/rumil/run`; on demand via Gwaihir `/audit [hours]`.
  - `galadriel/` — cron/scheduler. `gwaihir/` — Telegram ops bot.
  - `base.py` (the ABC), `_anthropic_mock.py` (Anthropic-shaped mocks for tool_use *and* chat-only callers), `_llama_index_mock.py` (deterministic hash embeddings for Finrod tests).
- **`core/`** — `config.py` (pydantic-settings singleton; per-tier model/provider routing), `models.py` (`AgentTask`/`AgentResult`), `redis_client.py`, `milvus_client.py`, `logging.py` (structlog + trace IDs).
- **`api/`** — FastAPI app. `main.py` lifespan builds the agents; `_make_checkpointer` picks `MemorySaver` (mock/dev) vs durable `AsyncSqliteSaver` (prod). Generic `POST /agents/{name}/run` reaches any agent.
- **`api/demo.py`**: public demo mode (`DEMO_MODE=true`). Allowlist middleware (everything except `/`, `/health`, `/metrics`, `/demo/*` returns 403), per-IP and daily-token budgets, a trace for the web page at `/`. Finrod is sealed to the demo corpus and Tom Bombadil is replaced by a stateless `DemoTom` (the real one reads Redis and its prompt holds club members' names and ratings). Shell is refused again in `Earendil.run`, `enqueue_task` and the worker via `core/demo.py`. See `docs/deploy-demo.md`.
- **`evals/` + `scripts/run_evals.py`**: routing and retrieval evals. CI runs `--mode mock --check` against `evals/results/baseline-mock.json`; after changing the gold set, corpus or mock, rerun with `--update-baseline`.
- **`core/judge.py` + `memory/lessons.md`**: opt-in judge (`run_with_judge`). Grades task + output against named checks via a forced tool call (`Evaluation`), retries with `payload["judge_feedback"]` up to 3 times, appends one line per failed check with the trace id. Skipped when `use_mock_llm` is on or `judge_enabled` is off. `litellm/config.yaml` defines the `arda-judge` alias; no proxy runs yet, so the judge calls Anthropic directly unless `JUDGE_BASE_URL` is set. Nothing calls it from the API yet. Checks have one YAML case each in `evals/cases/`, scored by deterministic predicates in mock mode.
- **`mcp_server/`** — MCP tools (`arda_execute / _query / _plan / _status`) that call the unified API (`api/main.py`) at `settings.arda_api_url`.

## Conventions & gotchas

- **Mock-by-default.** `settings.use_mock_llm` defaults to `True`; tests need no API keys. The Sauron client builder returns `MockAnthropicClient` unless `use_mock_llm=False` *and* `anthropic_api_key` is set. `mock_embedder_enabled` mirrors `use_mock_llm` — flipping `use_mock_llm` globally in a test cascades into Finrod's embedder (real torch). Gate narrowly or use the existing helpers.
- **Preserve the `BaseAgent.run` contract.** Sauron's result envelope (`result.result["intent"|"specialist"|"specialist_result"]`) is depended on by the API and e2e tests — keep it stable when changing internals.
- **Checkpointer is durable in prod only.** Dev/test = `MemorySaver` (file-free); prod = `AsyncSqliteSaver` at `settings.checkpointer_db_path` (`.arda/`, gitignored).
- **Import-time side effects exist.** `agents/tombombadil/agent.py` builds a module-level `FilmKnowledge()` at import, which reads `LETTERBOXD_EXPORT_DIR` in `__init__`. Tests needing hermeticity must clear env *before* importing it (see `tests/integration/conftest.py`).
- **Ruff** is authoritative (`select = E,F,I,B,UP,N,SIM`, line length 100). A few legacy dirs (`earendil/`, `tombombadil/`, `earendil-mcp/`) are excluded — don't lint-chase them.
- **Tests:** `pytest-asyncio` auto mode. `phase4`/`integration` markers gate tests needing live services; `tests/conftest.py` skips `phase4`.

- **Fresh-clone demo.** The demo script must run on a clean Mac clone with no local state; PR #92 (2026-09-26) fixed the last regression. Add one line here each time a session loses more than ten minutes to something this file should have said.

## Factory

Agent work follows `factory/AGENTS.md`: backlog row, own worktree (`factory/new-task.sh`), claims on hot files, one gate (`scripts/check.sh`), a different-family review (`factory/review.sh`), human merge.

## Git

Develop on the branch designated for the session; commit with clear messages; open a PR only when asked. Don't push to `main` directly. Force-push only rebased feature branches, with `--force-with-lease`.

## Agent skills

### Issue tracker

Issues and specs live in GitHub Issues for SolomonSmith-dev/arda (`gh` CLI). See `docs/agents/issue-tracker.md`.

### Triage labels

Five roles: needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix. See `docs/agents/triage-labels.md`.

### Domain docs

Single context: root `GLOSSARY.md` plus ADRs in `docs/decisions/`. See `docs/agents/domain.md`.

<!-- agent-team:begin -->
## agent-team

Managed by `agent-team configure` from `.agent-team/proposal.yaml`. Edit the proposal and re-run
`agent-team configure` instead of editing this block; text outside it is never changed.

- Default branch `main`; protected branches: unknown.
- Never push to the default branch or a protected branch: work on a branch and leave it for a human; do not open pull requests.
- Autonomy ceiling A3.
- `.agent-team/` holds agent-team runtime state and is gitignored; never commit it.
- Never read, print or commit secrets (`.env*`, key files).
- Commands (tool found by `agent-team init`; nothing was run to check them):
  - build: `uv build`
  - test: `uv run pytest`
  - lint: `uv run ruff check .`
<!-- agent-team:end -->

## ICM / Graphify

When `graphify-out/graph.json` exists, answer codebase questions with `graphify query "<q>"` (also `path` / `explain`) before grep or explore agents. Rebuild with `graphify update` after large structural changes. Dual Develop: Hermes-first product build; Cursor for git/PR/evals/parallel. No secrets in commits or docs. Ops spine: `~/Projects/personal-tech-ops`.
