"""Model check: two probes that show a model can be used.

Run by hand with `uv run python -m shopperbuddy.model_check`. The same
`check_model` function is what the model switch runs before it changes the model.
An exception's message is never kept: it may echo the key.
"""

from __future__ import annotations

import asyncio
import shutil
import time
from collections.abc import Callable, Sequence
from dataclasses import asdict, dataclass
from typing import Any

from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage
from langchain_core.tools import tool

from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import make_chat_model
from shopperbuddy.claude_cli import ClaudeCliChatModel
from shopperbuddy.config import Settings, load_settings

TEXT_PROMPT = "Reply with the single word ok."
TOOL_PROMPT = "Call the ping tool."
STATUS_REASONS = {401: "unauthorized", 402: "no_credit", 404: "unknown_model", 429: "rate_limited"}


@dataclass(frozen=True)
class CheckResult:
    """What the check found: `reason` is one of the words listed in the README."""

    ok: bool
    text_ok: bool
    tools_ok: bool
    latency_ms: int
    reason: str

    def to_json(self) -> dict[str, Any]:
        return asdict(self)


@tool
def ping() -> str:
    """Answer pong. The check offers it but never runs it."""
    return "pong"


def _reason_for(error: BaseException) -> str:
    if isinstance(error, TimeoutError):
        return "timeout"
    status = getattr(error, "status_code", None)
    return STATUS_REASONS.get(status, "error") if isinstance(status, int) else "error"


async def _text_probe(model: BaseChatModel) -> str:
    reply = await model.ainvoke(TEXT_PROMPT)
    return "ok" if str(reply.content).strip() else "no_text"


async def _tool_probe(model: BaseChatModel) -> str:
    reply = await model.bind_tools([ping], tool_choice="ping").ainvoke(TOOL_PROMPT)
    calls = reply.tool_calls if isinstance(reply, AIMessage) else []
    return "ok" if any(c["name"] == "ping" for c in calls) else "no_tool_call"


async def check_model(
    model: BaseChatModel, timeout_s: float, clock: Callable[[], float] = time.monotonic
) -> CheckResult:
    """Probe 1 (text), then probe 2 (tool call) only if probe 1 passed. Each gets `timeout_s`."""
    started = clock()
    text_ok = tools_ok = False
    reason = "ok"
    try:
        reason = await asyncio.wait_for(_text_probe(model), timeout_s)
        text_ok = reason == "ok"
        if text_ok:
            reason = await asyncio.wait_for(_tool_probe(model), timeout_s)
            tools_ok = reason == "ok"
    except Exception as error:  # the message is dropped on purpose
        reason = _reason_for(error)
    latency_ms = int(round((clock() - started) * 1000))
    return CheckResult(tools_ok, text_ok, tools_ok, latency_ms, reason)


def main(
    argv: Sequence[str] | None = None,
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
) -> int:
    """Print one line per probe and PASS or FAIL: <reason>. Exit 0 on pass, 1 on fail.

    Checks the `[model] start` choice when that is the Claude CLI and `claude` is installed,
    else the OpenRouter model.
    """
    settings = settings or load_settings()
    start = settings.start_choice
    cli = start if start is not None and start.backend == "claude_cli" else None
    if cli is not None and model is None and not shutil.which("claude"):
        cli = None  # the API falls back the same way when `claude` is not installed
    if cli is None and not settings.model_api_key:
        print("FAIL: no_key (no OPENROUTER_API_KEY set and no `claude` CLI on the PATH)")
        return 1
    if model is None:
        model = (
            ClaudeCliChatModel(model=cli.id)
            if cli is not None
            else make_chat_model(settings, load_catalog(settings.snapshot_path), max_retries=0)[0]
        )
    result = asyncio.run(check_model(model, settings.model_check_timeout_s))
    print(f"model: {settings.model_name if cli is None else cli.id}")
    print("text: PASS" if result.text_ok else f"text: FAIL: {result.reason}")
    if not result.text_ok:
        print("tool call: skipped")
    else:
        print("tool call: PASS" if result.tools_ok else f"tool call: FAIL: {result.reason}")
    print("PASS" if result.ok else f"FAIL: {result.reason}")
    return 0 if result.ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
