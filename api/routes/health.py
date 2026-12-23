from __future__ import annotations

from fastapi import APIRouter, Request, Response
from fastapi.responses import PlainTextResponse

from core.config import settings

router = APIRouter()


@router.get("/health")
def health(request: Request, response: Response) -> dict:
    ready = True
    if settings.demo_mode:
        rt = getattr(request.app.state, "demo", None)
        ready = bool(rt and rt.chunks and (settings.use_mock_llm or rt.live))
    if not ready:
        response.status_code = 503
    return {
        "status": "online" if ready else "unavailable",
        "agent": "earendil",
        "version": request.app.version,
        "commit": settings.arda_commit,
        "mode": "demo" if settings.demo_mode else "private",
    }


@router.get("/metrics", response_class=PlainTextResponse)
def metrics(request: Request) -> str:
    """Prometheus scrape endpoint. Returns ``""`` when prometheus_client
    isn't installed so the route stays callable on slim installs.
    """
    try:
        from prometheus_client import generate_latest

        output = generate_latest().decode("utf-8")
    except ImportError:
        output = "# prometheus_client not installed\n"
    rt = getattr(request.app.state, "demo", None)
    if rt:
        for name in ("requests", "refusals", "errors", "tokens"):
            metric = f"arda_demo_{name}_total"
            output += f"# TYPE {metric} counter\n{metric} {getattr(rt, name)}\n"
    return output
