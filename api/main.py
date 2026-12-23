from __future__ import annotations

import contextlib
from contextlib import AsyncExitStack, asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from langgraph.checkpoint.memory import MemorySaver
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver

from agents.earendil.agent import Earendil
from agents.finrod.agent import Finrod
from agents.finrod.store import default_persist_dir
from agents.rumil.agent import Rumil
from agents.sauron.agent import Sauron
from agents.tombombadil.agent import TomBombadil
from api.routes import agents as agents_routes
from api.routes import cron as cron_routes
from api.routes import health as health_routes
from api.routes import memory as memory_routes
from api.routes import query as query_routes
from api.routes import tasks as tasks_routes
from core.config import settings
from core.logging import get_logger
from core.redis_client import get_redis_async, get_redis_sync, redis_reachable
from core.sentry import init_sentry
from core.shell_policy import CommandNotAllowedError

log = get_logger("api.main")

API_TITLE = "ARDA"
API_VERSION = "0.3.0"


async def _make_checkpointer(stack: AsyncExitStack):
    """Sauron's LangGraph checkpointer.

    Dev/test (mock LLM) uses an in-process MemorySaver so the test
    suite stays file-free and fast. Production gets a durable
    AsyncSqliteSaver so Sauron's thread_id cross-turn memory actually
    survives restarts. The saver's lifetime is bound to `stack` (the
    app lifespan's AsyncExitStack).
    """
    if settings.use_mock_llm:
        return MemorySaver()

    db_path = Path(settings.checkpointer_db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    checkpointer = await stack.enter_async_context(
        AsyncSqliteSaver.from_conn_string(str(db_path))
    )
    await checkpointer.setup()
    return checkpointer


@asynccontextmanager
async def lifespan(app: FastAPI):
    key = settings.arda_api_key.strip()
    if not settings.demo_mode and key in {
        "", "replace-me", "replace-me-generate-with-openssl-rand-hex-32",
    }:
        raise RuntimeError("Set ARDA_API_KEY to a private, non-placeholder value")
    redis_up = redis_reachable()
    if redis_up:
        log.info("redis_connected")
    else:
        log.warning(
            "redis_unreachable",
            host=settings.redis_host,
            port=settings.redis_port,
        )

    if settings.demo_mode:
        from api.demo import build_runtime

        app.state.demo = await build_runtime()
        log.info("demo_mode_on", shell_execution="disabled")
        yield
        return

    async with AsyncExitStack() as stack:
        checkpointer = await _make_checkpointer(stack)

        earendil = Earendil()
        finrod = Finrod(persist_dir=default_persist_dir())
        tombombadil = TomBombadil()
        rumil = Rumil(finrod=finrod)
        sauron = Sauron(
            specialists={
                "earendil": earendil,
                "finrod": finrod,
                "tombombadil": tombombadil,
                "rumil": rumil,
            },
            checkpointer=checkpointer,
        )

        app.state.sauron = sauron
        app.state.earendil = earendil
        app.state.finrod = finrod
        app.state.tombombadil = tombombadil
        app.state.rumil = rumil
        log.info(
            "agents_registered",
            agents=["sauron", "earendil", "finrod", "tombombadil", "rumil"],
            checkpointer=type(checkpointer).__name__,
        )

        # D4: seed the Letterboxd daily sync job so bringing Galadriel up
        # is enough — the job exists even before an operator runs /sync.
        # Skipped without Redis: the seed would retry-with-backoff for ~20s
        # and still fail (#90). The next startup or /sync seeds it.
        if redis_up:
            try:
                from agents.tombombadil.sync_job import ensure_letterboxd_sync_cron

                ensure_letterboxd_sync_cron(get_redis_sync())
            except Exception as e:
                log.warning("letterboxd_sync_cron_ensure_failed", exception=str(e))
            try:
                from agents.rumil.cron import ensure_github_audit_cron

                ensure_github_audit_cron(get_redis_sync())
            except Exception as e:
                log.warning("github_audit_cron_ensure_failed", exception=str(e))
        else:
            log.warning("letterboxd_sync_cron_skipped", reason="redis_unreachable")

        yield

    with contextlib.suppress(Exception):
        await get_redis_async().aclose()


def create_app() -> FastAPI:
    # Demo mode hides the OpenAPI schema and docs UI along with everything else.
    docs = {"docs_url": None, "redoc_url": None, "openapi_url": None} if settings.demo_mode else {}
    app = FastAPI(title=API_TITLE, version=API_VERSION, lifespan=lifespan, **docs)
    if settings.demo_mode:
        from api.demo import install

        install(app)

    @app.exception_handler(CommandNotAllowedError)
    async def _command_not_allowed(_: Request, exc: CommandNotAllowedError) -> JSONResponse:
        return JSONResponse({"status": "refused", "error": str(exc)}, status_code=403)

    app.include_router(health_routes.router)
    app.include_router(tasks_routes.router)
    app.include_router(agents_routes.router)
    app.include_router(memory_routes.router)
    app.include_router(query_routes.router)
    app.include_router(cron_routes.router)
    return app


# Before create_app so the FastAPI integration wraps the app. No-op without SENTRY_DSN.
init_sentry()
app = create_app()
