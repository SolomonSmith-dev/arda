"""Sentry errors, tracing and logs. Inert unless SENTRY_DSN is set.

sentry-sdk 3.x collects request bodies, user info, LLM prompts and local
variables by default, so ``DATA_COLLECTION`` opts out of each one. The
scrubbers below are the second line: they mask secrets in whatever text is left.

Send a test event: ``python -m core.sentry``.
"""

from __future__ import annotations

import logging
import re
import sys
from collections.abc import MutableMapping
from pathlib import Path
from typing import Any

import sentry_sdk
from sentry_sdk.integrations.logging import LoggingIntegration, ignore_logger
from sentry_sdk.integrations.logging import ignore_logger_for_events as ignore_logger_events

from core.config import settings

FILTERED = "[Filtered]"
PRODUCTION_TRACES_SAMPLE_RATE = 0.2
DEV_TRACES_SAMPLE_RATE = 1.0

DATA_COLLECTION: dict[str, Any] = {
    "user_info": False,
    "cookies": {"mode": "off"},
    "http_headers": {"request": {"mode": "off"}},
    "http_bodies": [],
    "url_query_params": {"mode": "off"},
    "graphql": {"document": False, "variables": False},
    "gen_ai": {"inputs": False, "outputs": False},
    "mcp": {"inputs": False, "outputs": False},
    "database_query_data": False,
    "queues": False,
    "stack_frame_variables": False,
}

# structlog fields that may leave the host. Everything else (message previews,
# viewer names, Discord and Telegram ids, URLs, paths) stays on stderr only.
SAFE_LOG_FIELDS = frozenset(
    {
        "agent",
        "agent_task_id",
        "attempt",
        "duration_ms",
        "error",
        "error_type",
        "exc",
        "exception",
        "exception_type",
        "intent",
        "job_id",
        "kind",
        "latency_ms",
        "message_chars",
        "question_length",
        "reason",
        "refused",
        "response_length",
        "specialist",
        "specialist_status",
        "status",
        "status_code",
        "stop_reason",
        "task_id",
        "tier",
        "tool",
        "trace_id",
    }
)
_MAX_LOG_VALUE = 500
# The SDK adds these to spans and logs even with headers and user info off.
_DROPPED_ATTRIBUTES = frozenset({"user_agent.original"})

_SECRET_SETTINGS = (
    "arda_api_key",
    "anthropic_api_key",
    "discord_token",
    "tmdb_api_key",
    "telegram_bot_token",
    "github_token",
)

# Stack frames and argv carry absolute paths, and so the account's name.
_HOME = str(Path.home())

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"\bsk-[A-Za-z0-9_-]{16,}"), FILTERED),
    (re.compile(r"\b(?:gh[pousr]_|github_pat_)[A-Za-z0-9_]{20,}"), FILTERED),
    # Telegram bot token, which sits in the URL path (/bot<token>/sendMessage).
    (re.compile(r"\d{6,}:[A-Za-z0-9_-]{30,}"), FILTERED),
    # Discord bot token.
    (re.compile(r"\b[A-Za-z0-9_-]{23,28}\.[A-Za-z0-9_-]{6}\.[A-Za-z0-9_-]{27,}"), FILTERED),
    (re.compile(r"(?i)\b(bearer\s+)[A-Za-z0-9._~+/=-]{8,}"), rf"\1{FILTERED}"),
    (
        re.compile(
            r"(?i)((?:api[_-]?key|token|secret|password|passwd|pwd)=)[^&\s'\"\[]+",
        ),
        rf"\1{FILTERED}",
    ),
    # URL query strings in log text (httpx logs every request): film titles,
    # search terms, keys.
    (re.compile(r"(https?://[^\s?'\"]+\?)[^\s'\"]+"), rf"\1{FILTERED}"),
    # user:password@ in a connection URL.
    (re.compile(r"(://)[^/\s:@]+:[^/\s@]+@"), rf"\1{FILTERED}@"),
)

# Ends in "token", not "tokens": gen_ai.usage.input_tokens is a count.
_SECRET_KEY = re.compile(
    r"(?i)(authorization|cookie|password|passwd|secret|token|api[_-]?key|dsn)$"
)


def scrub_text(text: str) -> str:
    for name in _SECRET_SETTINGS:
        value = getattr(settings, name, "")
        if len(value) >= 8:
            text = text.replace(value, FILTERED)
    if len(_HOME) > 1:
        text = text.replace(_HOME, "~")
    for pattern, replacement in _SECRET_PATTERNS:
        text = pattern.sub(replacement, text)
    return text


def scrub(value: Any) -> Any:
    if isinstance(value, str):
        return scrub_text(value)
    if isinstance(value, dict):
        return {
            k: FILTERED if isinstance(k, str) and _SECRET_KEY.search(k) else scrub(v)
            for k, v in value.items()
        }
    if isinstance(value, list | tuple):
        return [scrub(v) for v in value]
    return value


def _before_send(event: Any, _hint: Any) -> Any:
    # Same reason as in _before_send_log: drop the raw log arguments.
    logentry = event.get("logentry")
    if isinstance(logentry, dict):
        event = {**event, "logentry": {k: v for k, v in logentry.items() if k != "params"}}
    return scrub(event)


def _before_breadcrumb(crumb: Any, _hint: Any) -> Any:
    # Redis keys carry Discord and Telegram ids: keep the command name only.
    if crumb.get("category") == "redis":
        crumb = {**crumb, "message": str(crumb.get("message") or "").split(" ")[0], "data": {}}
    return scrub(crumb)


def _before_send_log(log: Any, _hint: Any) -> Any:
    # Raw %-style arguments repeat what is in the body, but without the
    # "api_key=" around them that lets a pattern recognise a secret.
    attributes = {
        k: v
        for k, v in (log.get("attributes") or {}).items()
        if not k.startswith("sentry.message.parameter.") and k not in _DROPPED_ATTRIBUTES
    }
    return {**log, "body": scrub(log.get("body")), "attributes": scrub(attributes)}


def _before_send_span(span: Any, _hint: Any) -> Any:
    # The SDK keeps the original span if this raises, so fail closed instead.
    try:
        name = span.get("name") or ""
        attributes = {
            k: v for k, v in (span.get("attributes") or {}).items() if k not in _DROPPED_ATTRIBUTES
        }
        if attributes.get("sentry.origin") == "auto.db.redis":
            name = name.split(" ")[0]
            attributes.pop("db.redis.key", None)
            if "db.query.text" in attributes:
                attributes["db.query.text"] = name
        return {**span, "name": scrub(name), "attributes": scrub(attributes)}
    except Exception:
        return {**span, "name": "[scrub failed]", "attributes": {}}


def environment() -> str:
    if settings.sentry_environment:
        return settings.sentry_environment
    live = settings.demo_mode or not settings.use_mock_llm
    return "production" if live else "development"


def traces_sample_rate() -> float:
    return (
        PRODUCTION_TRACES_SAMPLE_RATE if environment() == "production" else DEV_TRACES_SAMPLE_RATE
    )


def init_sentry(**overrides: Any) -> bool:
    """Start Sentry if SENTRY_DSN is set. Returns whether it started."""
    dsn = settings.sentry_dsn.strip()
    if not dsn:
        return False

    options: dict[str, Any] = {
        "dsn": dsn,
        "environment": environment(),
        "server_name": "arda",  # the default is the host's name
        "traces_sample_rate": traces_sample_rate(),
        # Compose healthcheck and Prometheus scrapes would eat the span quota.
        # Matched at span start, when the name can still be the full URL.
        "ignore_spans": [re.compile(r"(?:(?:GET|HEAD) )?(?:https?://[^/]+)?/(?:health|metrics)")],
        # One service: no reason to add trace headers to Telegram, GitHub or Anthropic calls.
        "trace_propagation_targets": [],
        "data_collection": DATA_COLLECTION,
        "max_request_body_size": "never",
        # FastAPI, Starlette, httpx, redis and anthropic integrations enable
        # themselves. Stdlib logging has to be asked for in 3.x.
        "integrations": [LoggingIntegration(level=logging.INFO, event_level=logging.ERROR)],
        "before_send": _before_send,
        "before_breadcrumb": _before_breadcrumb,
        "before_send_log": _before_send_log,
        "before_send_span": _before_send_span,
    }
    try:
        sentry_sdk.init(**(options | overrides))
    except Exception as e:  # a bad DSN must not stop the API from starting
        logging.getLogger("core.sentry").warning("sentry_init_failed: %s", type(e).__name__)
        return False

    # Access log lines hold client addresses and query strings; tracing covers requests.
    ignore_logger("uvicorn.access")
    ignore_logger_events("uvicorn.access")
    return True


_LOG_METHODS = {
    "debug": sentry_sdk.logger.debug,
    "info": sentry_sdk.logger.info,
    "warn": sentry_sdk.logger.warning,
    "warning": sentry_sdk.logger.warning,
    "error": sentry_sdk.logger.error,
    "exception": sentry_sdk.logger.error,
    "critical": sentry_sdk.logger.fatal,
    "fatal": sentry_sdk.logger.fatal,
}


def forward_structlog(
    _logger: Any, method: str, event_dict: MutableMapping[str, Any]
) -> MutableMapping[str, Any]:
    """structlog processor. The app prints structlog straight to stderr, past
    stdlib logging, so LoggingIntegration never sees these lines."""
    send = _LOG_METHODS.get(method)
    if send is not None and sentry_sdk.get_client().is_active():
        attributes = {
            k: str(v)[:_MAX_LOG_VALUE] for k, v in event_dict.items() if k in SAFE_LOG_FIELDS
        }
        send(str(event_dict.get("event", "")), attributes=attributes)
    return event_dict


def send_test_event() -> str | None:
    """Send one error, one span and one log. Returns the error's event id."""
    # Sample the test span even in production.
    if not init_sentry(traces_sample_rate=1.0):
        return None
    with sentry_sdk.start_span(name="arda sentry test", parent_span=None):
        sentry_sdk.logger.info("arda_sentry_test_log")
        try:
            raise RuntimeError("ARDA Sentry test event")
        except RuntimeError as e:
            event_id = sentry_sdk.capture_exception(e)
    sentry_sdk.flush(timeout=10)
    return event_id


def main() -> int:
    event_id = send_test_event()
    if event_id is None:
        print("Sentry did not start: set SENTRY_DSN (and check it is valid).", file=sys.stderr)
        return 1
    print(f"Sent test event {event_id} (environment: {environment()}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
