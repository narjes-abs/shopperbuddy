"""LangSmith tracing, opt-in: on only when `LANGSMITH_API_KEY` is set, with personal details redacted.

The tracer is passed to the graph per run (see `api.py`); nothing is traced by setting other
LangSmith variables. A trace shows the graph nodes (the router and its goal), each tool call with
its arguments and result, and the model calls. Run data goes through `redact` before it leaves the
machine, and run metadata (which holds the model object) is not sent.
"""

from __future__ import annotations

import logging
import re
from collections.abc import Callable, Mapping
from typing import Any

from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.tracers.langchain import LangChainTracer
from langsmith import Client

KEY = "LANGSMITH_API_KEY"
PROJECT = "shopperbuddy"
REDACTED = "[redacted]"

_PATTERNS = (
    re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"),  # email
    re.compile(r"\+\d[\d\s().-]{6,}\d"),  # international phone number
    re.compile(r"\(\d{3}\)\s?\d{3}[\s.-]\d{4}\b"),  # US phone number with brackets
    re.compile(r"\b\d{3}[.-]\d{3}[.-]\d{4}\b"),  # US phone number with dots or dashes
    re.compile(r"\b0\d{3,4}[\s/-]?\d{6,8}\b"),  # national number with a leading 0, not a date
    re.compile(r"\blsv2_[a-z]{2}_[A-Za-z0-9_]{20,}"),  # LangSmith keys
    re.compile(r"\b(?:sk|ghp|xox[bp])[-_][A-Za-z0-9_-]{16,}"),  # API keys and tokens
)


def redact(data: Any) -> Any:
    """A copy of `data` with emails, phone numbers and key-like tokens replaced in every string."""
    if isinstance(data, str):
        for pattern in _PATTERNS:
            data = pattern.sub(REDACTED, data)
        return data
    if isinstance(data, Mapping):
        return {k: redact(v) for k, v in data.items()}
    if isinstance(data, list | tuple):
        return [redact(v) for v in data]
    return data


def make_tracer(env: Mapping[str, str]) -> BaseCallbackHandler | None:
    """A LangSmith tracer when the key is set, else None (tracing off). Sends nothing by itself."""
    key = env.get(KEY)
    if not key:
        return None
    client = Client(api_key=key, anonymizer=redact, hide_metadata=True)
    return LangChainTracer(client=client, project_name=PROJECT)


_installed = False
_previous_factory: Callable[..., logging.LogRecord] | None = None


class _RedactingRecord(logging.LogRecord):
    """A record whose formatted message is redacted. `msg` and `args` stay as they were, so
    formatters that read `args` (uvicorn's access log) and a wrong format string behave as
    they do without redaction.

    shortcut: uvicorn's access line is built from `args`, so a query string is not redacted;
    no route takes personal data there today, redact `args` item by item if one ever does."""

    def getMessage(self) -> str:
        return str(redact(super().getMessage()))


def install_log_redaction() -> None:
    """Redact emails, phone numbers and key-like tokens in every log record, at creation.

    A record factory (not a filter) so records of child loggers and of libraries are covered
    too, whichever handler writes them. The traceback of `logger.exception` is formatted and
    redacted here too, because handlers would format it later, unredacted.
    """
    global _installed, _previous_factory
    if _installed:
        return
    _installed = True
    previous = _previous_factory = logging.getLogRecordFactory()

    def factory(*args: Any, **kwargs: Any) -> logging.LogRecord:
        record = previous(*args, **kwargs)
        record.__class__ = _RedactingRecord
        if record.exc_info and record.exc_info[0] is not None:
            record.exc_text = redact(logging.Formatter().formatException(record.exc_info))
        return record

    logging.setLogRecordFactory(factory)


def uninstall_log_redaction() -> None:
    """Put the record factory back as it was before `install_log_redaction` (tests use it)."""
    global _installed, _previous_factory
    if _installed and _previous_factory is not None:
        logging.setLogRecordFactory(_previous_factory)
    _installed, _previous_factory = False, None
