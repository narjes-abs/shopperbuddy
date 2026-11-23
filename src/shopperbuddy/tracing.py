"""LangSmith tracing, opt-in: on only when `LANGSMITH_API_KEY` is set, with personal details redacted.

The tracer is passed to the graph per run (see `api.py`); nothing is traced by setting other
LangSmith variables. A trace shows the graph nodes (the router and its goal), each tool call with
its arguments and result, and the model calls. Run data goes through `redact` before it leaves the
machine, and run metadata (which holds the model object) is not sent.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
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
