"""Sentry starts only with a DSN, and nothing sensitive leaves the process."""

from __future__ import annotations

import logging
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import fakeredis
import pytest
import sentry_sdk
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sentry_sdk.transport import Transport

from core import sentry
from core.config import settings
from core.logging import get_logger

FAKE_DSN = "https://public@sentry.invalid/1"
# Assembled at run time so no secret scanner reads these as real credentials.
FAKE_TELEGRAM = "123456789" + ":" + "A" * 35
FAKE_ANTHROPIC = "sk-" + "ant-" + "b" * 30


class CaptureTransport(Transport):
    def __init__(self) -> None:
        super().__init__()
        self.sent: list[str] = []

    def capture_envelope(self, envelope: Any) -> None:
        for item in envelope.items:
            self.sent.append(item.payload.get_bytes().decode())

    @property
    def text(self) -> str:
        return "\n".join(self.sent)


def _shutdown() -> None:
    """Close the client and go back to the inactive one for the rest of the suite."""
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)


@pytest.fixture
def transport(monkeypatch: pytest.MonkeyPatch) -> Iterator[CaptureTransport]:
    monkeypatch.setattr(settings, "sentry_dsn", FAKE_DSN)
    capture = CaptureTransport()
    # No source context: it would quote this file's literals back into the payload.
    assert sentry.init_sentry(
        transport=capture,
        traces_sample_rate=1.0,
        data_collection=sentry.DATA_COLLECTION | {"frame_context_lines": 0},
    )
    yield capture
    _shutdown()


def test_no_dsn_means_no_sentry(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[Any] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    monkeypatch.setattr(settings, "sentry_dsn", "  ")

    assert sentry.init_sentry() is False
    assert sentry.main() == 1
    assert calls == []


def test_dsn_starts_sentry_with_pii_off(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: calls.append(kw))
    monkeypatch.setattr(settings, "sentry_dsn", FAKE_DSN)

    assert sentry.init_sentry() is True
    collection = calls[0]["data_collection"]
    assert collection["user_info"] is False
    assert collection["http_bodies"] == []
    assert collection["gen_ai"] == {"inputs": False, "outputs": False}
    assert collection["stack_frame_variables"] is False


def test_bad_dsn_does_not_stop_startup(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "sentry_dsn", "not-a-dsn")
    assert sentry.init_sentry() is False


@pytest.mark.parametrize(
    ("mock_llm", "demo", "override", "env", "rate"),
    [
        (True, False, "", "development", 1.0),
        (False, False, "", "production", 0.2),
        (True, True, "", "production", 0.2),
        (False, False, "staging", "staging", 1.0),
    ],
)
def test_environment_picks_sample_rate(
    monkeypatch: pytest.MonkeyPatch,
    mock_llm: bool,
    demo: bool,
    override: str,
    env: str,
    rate: float,
) -> None:
    monkeypatch.setattr(settings, "use_mock_llm", mock_llm)
    monkeypatch.setattr(settings, "demo_mode", demo)
    monkeypatch.setattr(settings, "sentry_environment", override)
    assert sentry.environment() == env
    assert sentry.traces_sample_rate() == rate


def test_errors_traces_and_logs_arrive_scrubbed(
    transport: CaptureTransport, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "arda_api_key", "configured-arda-key-value")
    app = FastAPI()

    @app.post("/boom/{n}")
    def boom(n: int, body: dict) -> None:
        local_value = body["note"]  # noqa: F841 - must not be sent as a frame variable
        get_logger("t").warning(
            "boom_log", task_id="t-1", text_preview="private-chat-words", exc=FAKE_ANTHROPIC
        )
        logging.getLogger("lib").warning(
            "GET https://api.telegram.org/bot%s/send?api_key=%s", FAKE_TELEGRAM, "plainvalue123"
        )
        logging.getLogger("lib").warning("GET %s", "https://api.example/s?query=searched-words")
        raise RuntimeError(f"failed with {settings.arda_api_key}")

    client = TestClient(app, raise_server_exceptions=False)
    res = client.post(
        "/boom/1?q=query-string-words",
        json={"note": "request-body-words"},
        headers={
            "x-api-key": "header-key-words",
            "x-forwarded-for": "203.0.113.9",
            "user-agent": "agent-string-words",
        },
        cookies={"sid": "cookie-words"},
    )
    assert res.status_code == 500
    sentry_sdk.flush(timeout=5)

    sent = transport.text
    assert "RuntimeError" in sent  # error
    assert "/boom/{n}" in sent  # trace
    assert "boom_log" in sent and "t-1" in sent  # structlog line
    assert "api.telegram.org" in sent  # stdlib log line
    for leaked in (
        "configured-arda-key-value",
        FAKE_TELEGRAM,
        FAKE_ANTHROPIC,
        "plainvalue123",
        "private-chat-words",
        "request-body-words",
        "query-string-words",
        "header-key-words",
        "203.0.113.9",
        "cookie-words",
        "agent-string-words",
        "searched-words",
    ):
        assert leaked not in sent, leaked
    assert str(Path.home()) not in sent


def test_redis_keys_and_health_checks_stay_out(transport: CaptureTransport) -> None:
    app = FastAPI()

    @app.get("/health")
    def health() -> dict:
        return {}

    @app.get("/agents/health")
    def agents_health() -> dict:
        return {}

    @app.get("/work")
    def work() -> dict:
        fakeredis.FakeRedis().set("tom:history:998877665544", "stored-value-words")
        raise RuntimeError("after redis")

    client = TestClient(app, raise_server_exceptions=False)
    client.get("/health")
    client.get("/agents/health")
    client.get("/work")
    sentry_sdk.flush(timeout=5)

    sent = transport.text
    assert "after redis" in sent
    assert "/work" in sent
    assert "/agents/health" in sent
    assert '"/health"' not in sent
    assert "998877665544" not in sent
    assert "stored-value-words" not in sent


def test_test_event_command(monkeypatch: pytest.MonkeyPatch) -> None:
    capture = CaptureTransport()
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **kw: real_init(**kw, transport=capture))
    monkeypatch.setattr(settings, "sentry_dsn", FAKE_DSN)
    try:
        assert sentry.main() == 0
        for expected in ("ARDA Sentry test event", "arda_sentry_test_log", "arda sentry test"):
            assert expected in capture.text, expected
    finally:
        _shutdown()
