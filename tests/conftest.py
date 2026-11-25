"""Shared fixtures: a live API (Demo model, temp threads file) on a free port."""

from __future__ import annotations

import json
import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import ModelChoice, Settings
from shopperbuddy.tracing import uninstall_log_redaction


@pytest.fixture(autouse=True)
def empty_page_cache() -> Iterator[None]:
    """The client's page data cache lives in the process; every test starts with it empty."""
    import data_cache

    data_cache.clear()
    yield
    data_cache.clear()


@pytest.fixture
def panel_api_url(tmp_path: Path) -> Iterator[str]:
    """A test API with `[developer] panel = true` and three choices: `pass-model` passes the
    model check, `fail-model` answers text but never calls the tool (`no_tool_call`)."""
    settings = Settings(
        model_name="start-model",
        model_base_url="http://localhost:0",
        system_prompt="You are a test assistant.",
        iteration_limit=14,
        threads_path=tmp_path / "data" / "threads.sqlite",
        app_path=tmp_path / "data" / "app.sqlite",
        model_api_key="k",
        model_choices=(
            ModelChoice("start-model", "Start model", "openrouter"),
            ModelChoice("pass-model", "Passing model", "openrouter"),
            ModelChoice("fail-model", "Failing model", "openrouter"),
        ),
        developer_panel=True,
    )
    built: dict[str, BaseChatModel] = {
        "pass-model": ScriptedChatModel(script=["ok", tool_call("ping", {})]),
        "fail-model": ScriptedChatModel(script=["ok", "I cannot call tools"]),
    }
    app = create_app(
        settings,
        ScriptedChatModel(script=["hi"]),
        "openrouter",
        model_factory=lambda c, max_retries=None: built[c.id],
    )
    yield from serve(app)


@pytest.fixture(autouse=True)
def _no_live_product_lookup(monkeypatch: pytest.MonkeyPatch) -> None:
    """No app a test builds looks products up on the network, even from the shipped config."""
    from dataclasses import replace

    from shopperbuddy import api, open_catalog

    def offline(settings: Settings, seed: Any, *args: Any) -> open_catalog.OpenCatalog:
        return open_catalog.make_open_catalog(replace(settings, open_catalog=False), seed, *args)

    monkeypatch.setattr(api, "make_open_catalog", offline)


@pytest.fixture(autouse=True)
def _no_real_claude_cli(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """No test starts the real `claude` CLI: a call is recorded, refused, and fails the test."""
    started: list[list[str]] = []

    async def refuse(argv: list[str], stdin: str, timeout_s: float) -> tuple[int, str]:
        started.append(argv)
        raise AssertionError("a test tried to start the real claude CLI")

    monkeypatch.setattr("shopperbuddy.claude_cli.run_claude", refuse)
    yield
    assert not started


@pytest.fixture(autouse=True)
def _restore_log_factory() -> Iterator[None]:
    """`create_app` installs log redaction process-wide; undo it after every test."""
    yield
    uninstall_log_redaction()


def tool_call(name: str, args: dict[str, Any], call_id: str = "call-1") -> AIMessage:
    """An assistant message that asks for one tool call."""
    return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])


class ScriptedChatModel(BaseChatModel):
    """Replies with the scripted messages in order; text streams word by word.

    `bind_tools` returns the model itself, so it works in a tool-calling graph.
    A string in the script is a plain text reply; an AIMessage is sent as is.
    """

    script: list[str | AIMessage]
    cursor: int = 0
    bind_kwargs: list[dict[str, Any]] = []  # what each bind_tools call was given, for tests

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Any, **kwargs: Any) -> ScriptedChatModel:
        self.bind_kwargs.append(kwargs)
        return self

    def _next(self) -> AIMessage:
        item = self.script[self.cursor]
        self.cursor += 1
        return AIMessage(content=item) if isinstance(item, str) else item

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=self._next())])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        message = self._next()
        if message.tool_calls:
            chunks = [
                {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
                for i, c in enumerate(message.tool_calls)
            ]
            yield ChatGenerationChunk(message=AIMessageChunk(content="", tool_call_chunks=chunks))  # type: ignore[arg-type]
            return
        words = str(message.content).split(" ")
        for word in [w + " " for w in words[:-1]] + [words[-1]]:
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
    return port


def serve(app: Any, intro_seen: bool = True) -> Iterator[str]:
    """Run `app` on a free port in a thread; yield its URL.

    The profile starts fresh, with the intro marked as seen when asked."""
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{url}/health").status_code == 200:
                break
        except httpx.TransportError:
            time.sleep(0.1)
    else:
        raise RuntimeError("test API did not start")
    if intro_seen:
        httpx.put(f"{url}/profile", json={"onboarding_seen": True}).raise_for_status()
    yield url
    server.should_exit = True
    thread.join(timeout=10)


@pytest.fixture
def api_url(tmp_path: Path) -> Iterator[str]:
    """The usual test API: the intro is already seen, so the page lands on Home."""
    yield from serve(_test_app(tmp_path))


@pytest.fixture
def fresh_api_url(tmp_path: Path) -> Iterator[str]:
    """A test API with a fresh profile: the first open shows the onboarding slides."""
    yield from serve(_test_app(tmp_path), intro_seen=False)


def _test_app(tmp_path: Path) -> Any:
    settings = Settings(
        model_name="test-model",
        model_base_url="http://localhost:0",
        system_prompt="You are a test assistant.",
        iteration_limit=14,
        threads_path=tmp_path / "data" / "threads.sqlite",
        app_path=tmp_path / "data" / "app.sqlite",
        model_api_key=None,
    )
    return create_app(settings=settings, model=DemoChatModel(catalog=load_catalog()), model_kind="demo")


@pytest.fixture(autouse=True)
def no_langsmith_in_tests(monkeypatch: pytest.MonkeyPatch) -> None:
    """A developer's LangSmith key must never make a test send traces."""
    for name in ("LANGSMITH_API_KEY", "LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        monkeypatch.delenv(name, raising=False)
