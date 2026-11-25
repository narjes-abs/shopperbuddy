"""The Claude CLI runner: its JSON reply contract, its command line, the check and the switch.

No test here starts the real CLI: the model takes a fake runner, and conftest refuses the real one.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.tools import tool
from test_api import parse_sse

from shopperbuddy.agent import classify
from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.claude_cli import ClaudeCliChatModel
from shopperbuddy.claude_cli import run_claude as real_run_claude
from shopperbuddy.config import ModelChoice, Settings, load_settings
from shopperbuddy.model_check import check_model, ping
from shopperbuddy.models import start_model

TEXT = '{"text": "ok"}'
PING = '{"tool_calls": [{"name": "ping", "args": {}}]}'


@tool
def lookup(query: str) -> str:
    """Look something up."""
    return query


class FakeRunner:
    """Answers each call with the next scripted reply (a `result` string) and records the calls."""

    def __init__(self, *replies: str | tuple[int, str]) -> None:
        self.replies = list(replies)
        self.calls: list[tuple[list[str], str]] = []

    async def __call__(self, argv: list[str], stdin: str, timeout_s: float) -> tuple[int, str]:
        self.calls.append((argv, stdin))
        reply = self.replies.pop(0)
        if isinstance(reply, tuple):
            return reply
        return 0, json.dumps({"type": "result", "is_error": False, "result": reply})


def model(runner: FakeRunner, **fields: Any) -> ClaudeCliChatModel:
    return ClaudeCliChatModel(model="sonnet", runner=runner, **fields)


def ask(chat: Any, text: str = "hi") -> AIMessage:
    reply = asyncio.run(chat.ainvoke([HumanMessage(text)]))
    assert isinstance(reply, AIMessage)
    return reply


def test_a_text_reply_becomes_the_message_content() -> None:
    assert ask(model(FakeRunner(TEXT))).content == "ok"


def test_a_tool_call_for_an_offered_tool_becomes_a_tool_call() -> None:
    chat = model(FakeRunner('{"tool_calls": [{"name": "lookup", "args": {"query": "sony"}}]}'))
    reply = ask(chat.bind_tools([lookup]))
    assert [(c["name"], c["args"]) for c in reply.tool_calls] == [("lookup", {"query": "sony"})]
    assert str(reply.tool_calls[0]["id"]).startswith("cli-")


def test_several_tool_calls_in_one_reply_get_distinct_ids() -> None:
    two = '{"tool_calls": [{"name": "lookup", "args": {"query": "a"}}, {"name": "lookup", "args": {"query": "b"}}]}'
    reply = ask(model(FakeRunner(two)).bind_tools([lookup]))
    ids = [c["id"] for c in reply.tool_calls]
    assert len(ids) == 2 and len(set(ids)) == 2


def test_a_fenced_reply_is_read() -> None:
    assert ask(model(FakeRunner('```json\n{"text": "ok"}\n```'))).content == "ok"


def test_invalid_json_is_asked_again_once() -> None:
    runner = FakeRunner("sure thing", TEXT)
    assert ask(model(runner)).content == "ok"
    assert len(runner.calls) == 2
    assert "not valid" in runner.calls[1][1] and "not valid" not in runner.calls[0][1]


def test_invalid_twice_raises_without_echoing_the_reply() -> None:
    runner = FakeRunner("secret words one", "secret words two")
    with pytest.raises(ValueError) as error:
        ask(model(runner))
    assert len(runner.calls) == 2
    assert "secret" not in str(error.value)


def test_a_tool_that_was_not_offered_counts_as_invalid() -> None:
    runner = FakeRunner('{"tool_calls": [{"name": "delete_all", "args": {}}]}', TEXT)
    assert ask(model(runner).bind_tools([lookup])).content == "ok"
    assert len(runner.calls) == 2
    with pytest.raises(ValueError):
        ask(model(FakeRunner(PING, PING)))  # no tools offered at all


def test_a_forced_tool_is_asked_for_again_once_then_a_text_answer_stands() -> None:
    forced = model(FakeRunner(TEXT, PING)).bind_tools([ping], tool_choice="ping")
    assert [c["name"] for c in ask(forced).tool_calls] == ["ping"]
    runner = FakeRunner(TEXT, TEXT)
    reply = ask(model(runner).bind_tools([ping], tool_choice="ping"))
    assert (len(runner.calls), reply.tool_calls, reply.content) == (2, [], "ok")


def test_a_non_zero_exit_raises_and_is_not_retried() -> None:
    runner = FakeRunner((1, "boom with details"))
    with pytest.raises(RuntimeError) as error:
        ask(model(runner))
    assert len(runner.calls) == 1
    assert "details" not in str(error.value)


def test_a_cli_error_result_raises() -> None:
    runner = FakeRunner((0, json.dumps({"is_error": True, "result": "credit balance is low"})))
    with pytest.raises(RuntimeError, match="reported an error"):
        ask(model(runner))


def test_the_command_line_is_a_plain_model_call_with_no_tools_or_settings() -> None:
    runner = FakeRunner(TEXT)
    ask(model(runner))
    argv, stdin = runner.calls[0]
    assert argv[:2] == ["claude", "-p"]
    assert argv[argv.index("--output-format") + 1] == "json"
    assert argv[argv.index("--model") + 1] == "sonnet"
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[argv.index("--setting-sources") + 1] == ""
    assert "--bare" not in argv
    assert stdin == "Shopper: hi"


def test_system_messages_go_in_the_system_prompt_and_the_rest_on_stdin() -> None:
    runner = FakeRunner(TEXT)
    chat = model(runner).bind_tools([lookup])
    history = [
        SystemMessage("Be brief."),
        HumanMessage("best price for the sony headphones"),
        AIMessage(content="", tool_calls=[{"name": "lookup", "args": {"query": "sony"}, "id": "c1"}]),
        ToolMessage(content='{"type": "product"}', tool_call_id="c1", name="lookup"),
    ]
    asyncio.run(chat.ainvoke(history))
    argv, stdin = runner.calls[0]
    system = argv[argv.index("--system-prompt") + 1]
    assert "Be brief." in system and '"lookup"' in system and "JSON" in system
    assert stdin.splitlines() == [
        "Shopper: best price for the sony headphones",
        'Assistant called lookup: {"query": "sony"}',
        'Tool result (lookup): {"type": "product"}',
    ]


def test_the_real_runner_starts_no_shell_in_an_empty_folder_without_the_openrouter_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen: dict[str, Any] = {}

    class Process:
        returncode: int | None = 0

        async def communicate(self, data: bytes) -> tuple[bytes, bytes]:
            seen["stdin"] = data
            seen["empty"] = not any(Path(seen["cwd"]).iterdir())
            return b'{"result": "x"}', b""

    async def fake_exec(*argv: str, **kwargs: Any) -> Process:
        seen.update(argv=list(argv), cwd=kwargs["cwd"], env=kwargs["env"])
        return Process()

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-not-real")
    monkeypatch.setattr("shopperbuddy.claude_cli.asyncio.create_subprocess_exec", fake_exec)
    code, out = asyncio.run(real_run_claude(["claude", "-p"], "hello", 5))
    assert (code, out, seen["argv"], seen["stdin"]) == (0, '{"result": "x"}', ["claude", "-p"], b"hello")
    assert seen["empty"] and "OPENROUTER_API_KEY" not in seen["env"]


# ---- the model check

def test_the_check_passes_on_a_text_reply_then_a_ping_call() -> None:
    result = asyncio.run(check_model(model(FakeRunner(TEXT, PING)), 5))
    assert (result.ok, result.text_ok, result.tools_ok, result.reason) == (True, True, True, "ok")


def test_the_check_fails_with_no_tool_call_when_the_ping_is_not_called() -> None:
    result = asyncio.run(check_model(model(FakeRunner(TEXT, TEXT, TEXT)), 5))
    assert (result.ok, result.text_ok, result.reason) == (False, True, "no_tool_call")


def test_the_check_reports_a_timeout() -> None:
    async def slow(argv: list[str], stdin: str, timeout_s: float) -> tuple[int, str]:
        await asyncio.sleep(1)
        return 0, "{}"

    result = asyncio.run(check_model(ClaudeCliChatModel(model="sonnet", runner=slow), 0.05))
    assert (result.ok, result.reason) == (False, "timeout")


# ---- the router and a turn

def test_the_router_gets_its_goal_from_a_forced_route_call() -> None:
    runner = FakeRunner('{"tool_calls": [{"name": "Route", "args": {"goal": "deal"}}]}')
    goal = asyncio.run(classify(model(runner), [HumanMessage("best price for the sony headphones")]))
    assert goal == "deal"
    assert "You must call the tool Route." in runner.calls[0][0][runner.calls[0][0].index("--system-prompt") + 1]


def settings_with_cli(tmp_path: Path, **changes: Any) -> Settings:
    shipped = load_settings(Path("config/shopperbuddy.toml"), env={})
    fields = {"threads_path": tmp_path / "t.sqlite", "app_path": tmp_path / "a.sqlite", "model_api_key": None, "model_start": "sonnet"}
    return replace(shipped, **{**fields, **changes})


def test_a_turn_streams_the_cli_reply_as_tokens_and_reports_the_cli_model(tmp_path: Path) -> None:
    runner = FakeRunner(
        '{"tool_calls": [{"name": "Route", "args": {"goal": "unclear"}}]}',
        '{"text": "Which product do you mean?"}',
    )
    app = create_app(settings_with_cli(tmp_path), model(runner), "claude_cli")
    with TestClient(app) as client:
        events = parse_sse(client.post("/conversations/cli1/messages", json={"text": "hello"}).text)
    assert "".join(d["text"] for n, d in events if n == "token") == "Which product do you mean?"
    assert [d["model"] for n, d in events if n == "done"] == ["claude_cli"]


def test_a_failing_cli_ends_the_turn_with_the_one_safe_error_event(tmp_path: Path) -> None:
    app = create_app(settings_with_cli(tmp_path), model(FakeRunner((1, "stderr secrets"))), "claude_cli")
    with TestClient(app) as client:
        events = parse_sse(client.post("/conversations/cli2/messages", json={"text": "hello"}).text)
    assert [n for n, _ in events] == ["error"]
    assert "secrets" not in json.dumps(events)


# ---- start, picker and switch through the API

def with_claude(monkeypatch: pytest.MonkeyPatch, found: bool) -> None:
    monkeypatch.setattr("shopperbuddy.models.shutil.which", lambda name: "/bin/claude" if found else None)


def test_the_start_choice_is_the_cli_when_claude_is_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, True)
    chat, kind = start_model(settings_with_cli(tmp_path), load_catalog())
    assert (kind, isinstance(chat, ClaudeCliChatModel) and chat.model) == ("claude_cli", "sonnet")
    with TestClient(create_app(settings_with_cli(tmp_path))) as client:
        assert client.get("/health").json() == {"status": "ok", "model": "claude_cli", "model_id": "sonnet", "catalog_version": "sample", "deal_fresh_hours": 24, "max_message_chars": 500}
        active = client.get("/models").json()["active"]
    assert active == {"id": "sonnet", "label": "Claude CLI", "backend": "claude_cli"}


def test_the_start_falls_back_to_demo_without_claude_and_without_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, False)
    chat, kind = start_model(settings_with_cli(tmp_path), load_catalog())
    assert (kind, isinstance(chat, DemoChatModel)) == ("demo", True)
    with TestClient(create_app(settings_with_cli(tmp_path))) as client:
        assert client.get("/health").json()["model"] == "demo"
        assert client.get("/models").json()["active"]["label"] == "Demo"


def test_the_start_falls_back_to_openrouter_without_claude_but_with_a_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, False)
    _, kind = start_model(settings_with_cli(tmp_path, model_api_key="k"), load_catalog())
    assert kind == "openrouter"


def test_no_start_line_keeps_the_old_rule_even_when_claude_is_installed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, True)
    _, kind = start_model(settings_with_cli(tmp_path, model_start=None), load_catalog())
    assert kind == "demo"


def test_switching_to_the_cli_needs_no_key_and_runs_the_normal_check(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, False)
    runner = FakeRunner(TEXT, PING)
    app = create_app(
        settings_with_cli(tmp_path),
        model_factory=lambda choice, max_retries=None: ClaudeCliChatModel(model=choice.id, runner=runner),
    )
    with TestClient(app) as client:
        response = client.put("/models/active", json={"id": "sonnet"})
        health = client.get("/health").json()
    assert response.status_code == 200 and response.json()["check"]["ok"] is True
    assert health == {"status": "ok", "model": "claude_cli", "model_id": "sonnet", "catalog_version": "sample", "deal_fresh_hours": 24, "max_message_chars": 500}
    assert len(runner.calls) == 2  # the text probe, then the tool probe


def test_a_cli_that_answers_text_for_the_ping_is_not_switched_to(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with_claude(monkeypatch, False)
    runner = FakeRunner(TEXT, TEXT, TEXT)
    app = create_app(
        settings_with_cli(tmp_path),
        model_factory=lambda choice, max_retries=None: ClaudeCliChatModel(model=choice.id, runner=runner),
    )
    with TestClient(app) as client:
        response = client.put("/models/active", json={"id": "sonnet"})
        health = client.get("/health").json()
    assert (response.status_code, response.json()["reason"]) == (409, "no_tool_call")
    assert health["model"] == "demo"


def test_openrouter_still_needs_a_key_to_switch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with_claude(monkeypatch, False)
    with TestClient(create_app(settings_with_cli(tmp_path))) as client:
        response = client.put("/models/active", json={"id": "openai/gpt-4.1-mini"})
    assert (response.status_code, response.json()["reason"]) == (409, "no_key")


def test_the_choices_table_lists_the_three_runners_in_order() -> None:
    shipped = load_settings(Path("config/shopperbuddy.toml"), env={})
    assert [(c.label, c.backend) for c in shipped.model_choices] == [
        ("Demo", "demo"),
        ("OpenRouter", "openrouter"),
        ("Claude CLI", "claude_cli"),
    ]
    assert shipped.model_start == "openai/gpt-4.1-mini" and shipped.developer_panel is True
    assert ModelChoice("sonnet", "Claude CLI", "claude_cli") in shipped.model_choices
