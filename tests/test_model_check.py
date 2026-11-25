"""Model check (UX 06): two probes, one reason, never the key."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult

from shopperbuddy.config import Settings
from shopperbuddy.model_check import CheckResult, check_model, main
from conftest import ScriptedChatModel, tool_call

SENTINEL = "KEY-SENTINEL-4242"


class RaisingModel(ScriptedChatModel):
    """Fails on every call; `status` is put on the exception as `status_code` when set."""

    status: int | None = None
    message: str = "boom"
    calls: int = 0

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        self.calls += 1
        error = RuntimeError(self.message)
        if self.status is not None:
            error.status_code = self.status  # type: ignore[attr-defined]
        raise error


class SlowModel(ScriptedChatModel):
    delay_s: float = 1.0

    async def _agenerate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: Any = None,
        **kwargs: Any,
    ) -> ChatResult:
        await asyncio.sleep(self.delay_s)
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content="ok"))])


def run(model: Any, timeout_s: float = 5.0, **kwargs: Any) -> CheckResult:
    return asyncio.run(check_model(model, timeout_s, **kwargs))


def settings(key: str | None) -> Settings:
    return Settings(
        model_name="test/model",
        model_base_url="http://localhost:0",
        system_prompt="x",
        iteration_limit=14,
        threads_path=Path("t.sqlite"),
        app_path=Path("a.sqlite"),
        model_api_key=key,
    )


def test_passing_model_gives_ok_and_integer_latency() -> None:
    result = run(ScriptedChatModel(script=["ok", tool_call("ping", {})]))
    body = result.to_json()
    assert set(body) == {"ok", "text_ok", "tools_ok", "latency_ms", "reason"}
    assert (body["ok"], body["text_ok"], body["tools_ok"], body["reason"]) == (
        True,
        True,
        True,
        "ok",
    )
    assert isinstance(body["latency_ms"], int)


def test_latency_is_both_probes_from_the_injected_clock() -> None:
    ticks = iter([10.0, 10.25])
    result = run(
        ScriptedChatModel(script=["ok", tool_call("ping", {})]), clock=lambda: next(ticks)
    )
    assert result.latency_ms == 250


def test_reply_without_tool_call_gives_no_tool_call() -> None:
    result = run(ScriptedChatModel(script=["ok", "I cannot call tools"]))
    assert (result.ok, result.text_ok, result.tools_ok, result.reason) == (
        False,
        True,
        False,
        "no_tool_call",
    )


def test_tool_call_with_another_name_gives_no_tool_call() -> None:
    result = run(ScriptedChatModel(script=["ok", tool_call("deal_search", {})]))
    assert (result.tools_ok, result.reason) == (False, "no_tool_call")


@pytest.mark.parametrize(
    ("status", "reason"),
    [
        (401, "unauthorized"),
        (402, "no_credit"),
        (404, "unknown_model"),
        (429, "rate_limited"),
        (500, "error"),
        (None, "error"),
    ],
)
def test_exception_maps_to_one_reason_and_skips_probe_two(
    status: int | None, reason: str
) -> None:
    model = RaisingModel(script=["ok", tool_call("ping", {})], status=status)
    result = run(model)
    assert (result.ok, result.tools_ok, result.reason) == (False, False, reason)
    assert model.calls == 1


def test_second_probe_exception_keeps_text_ok() -> None:
    class SecondFails(ScriptedChatModel):
        def _next(self) -> AIMessage:
            if self.cursor == 1:
                raise RuntimeError("late")
            return super()._next()

    result = run(SecondFails(script=["ok", "x"]))
    assert (result.text_ok, result.tools_ok, result.reason) == (True, False, "error")


def test_slow_model_gives_timeout() -> None:
    result = run(SlowModel(script=[], delay_s=1.0), timeout_s=0.05)
    assert (result.ok, result.text_ok, result.tools_ok, result.reason) == (
        False,
        False,
        False,
        "timeout",
    )


def test_empty_first_reply_gives_no_text_and_skips_probe_two() -> None:
    model = ScriptedChatModel(script=["", tool_call("ping", {})])
    result = run(model)
    assert (result.text_ok, result.tools_ok, result.reason) == (False, False, "no_text")
    assert model.cursor == 1


def test_main_without_key_prints_fail_no_key_and_makes_no_call(
    capsys: pytest.CaptureFixture[str],
) -> None:
    for key in (None, ""):
        model = ScriptedChatModel(script=["ok", tool_call("ping", {})])
        code = main([], settings=settings(key), model=model)
        assert (code, capsys.readouterr().out) == (
            1,
            "FAIL: no_key (no OPENROUTER_API_KEY set and no `claude` CLI on the PATH)\n",
        )
        assert model.cursor == 0


def test_main_with_cli_start_but_no_claude_on_path_says_why(
    capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    from dataclasses import replace

    from shopperbuddy.config import ModelChoice

    monkeypatch.setattr("shopperbuddy.model_check.shutil.which", lambda name: None)
    cli = replace(
        settings(None), model_choices=(ModelChoice("sonnet", "Claude CLI", "claude_cli"),), model_start="sonnet"
    )
    assert main([], settings=cli) == 1
    assert "no OPENROUTER_API_KEY set" in capsys.readouterr().out


def test_main_checks_the_cli_start_choice_without_a_key(capsys: pytest.CaptureFixture[str]) -> None:
    from dataclasses import replace

    from shopperbuddy.config import ModelChoice

    cli = replace(
        settings(None), model_choices=(ModelChoice("sonnet", "Claude CLI", "claude_cli"),), model_start="sonnet"
    )
    code = main([], settings=cli, model=ScriptedChatModel(script=["ok", tool_call("ping", {})]))
    assert code == 0
    assert capsys.readouterr().out.splitlines() == ["model: sonnet", "text: PASS", "tool call: PASS", "PASS"]


def test_main_passing_model_prints_lines_and_returns_zero(
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = ScriptedChatModel(script=["ok", tool_call("ping", {})])
    code = main([], settings=settings("k"), model=model)
    assert code == 0
    assert capsys.readouterr().out.splitlines() == [
        "model: test/model",
        "text: PASS",
        "tool call: PASS",
        "PASS",
    ]


def test_main_tool_probe_failure_prints_reason_and_returns_one(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code = main([], settings=settings("k"), model=ScriptedChatModel(script=["ok", "no"]))
    assert code == 1
    assert capsys.readouterr().out.splitlines() == [
        "model: test/model",
        "text: PASS",
        "tool call: FAIL: no_tool_call",
        "FAIL: no_tool_call",
    ]


def test_main_text_failure_skips_tool_line(capsys: pytest.CaptureFixture[str]) -> None:
    code = main([], settings=settings("k"), model=ScriptedChatModel(script=[""]))
    assert code == 1
    assert capsys.readouterr().out.splitlines() == [
        "model: test/model",
        "text: FAIL: no_text",
        "tool call: skipped",
        "FAIL: no_text",
    ]


def test_main_never_prints_the_key_even_when_the_error_echoes_it(
    capsys: pytest.CaptureFixture[str],
) -> None:
    model = RaisingModel(script=[], message=f"bad key {SENTINEL}", status=401)
    code = main([], settings=settings(SENTINEL), model=model)
    out = capsys.readouterr()
    assert code == 1
    assert "SENTINEL" not in out.out + out.err
    assert "4242" not in out.out + out.err
    assert "FAIL: unauthorized" in out.out


def test_make_chat_model_passes_max_retries_to_the_client() -> None:
    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.chat_models import make_chat_model

    model, _ = make_chat_model(settings("k"), load_catalog(), max_retries=0)
    assert model.max_retries == 0  # type: ignore[attr-defined]


def test_main_builds_the_model_without_retries(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: dict[str, Any] = {}

    def fake_make(s: Settings, catalog: Any, max_retries: int | None = None) -> Any:
        seen["max_retries"] = max_retries
        return ScriptedChatModel(script=["ok", tool_call("ping", {})]), "openrouter"

    monkeypatch.setattr("shopperbuddy.model_check.make_chat_model", fake_make)
    assert main([], settings=settings("k")) == 0
    assert seen["max_retries"] == 0


def test_the_tool_probe_forces_the_ping_tool_like_the_router_forces_route() -> None:
    model = ScriptedChatModel(script=["ok", tool_call("ping", {})], bind_kwargs=[])
    run(model)
    assert model.bind_kwargs == [{"tool_choice": "ping"}]
