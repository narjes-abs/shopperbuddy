"""The model registry (UX 07): start model, allow-list, checked switch."""

from __future__ import annotations

import asyncio
from pathlib import Path

import pytest
from conftest import ScriptedChatModel, tool_call
from langchain_core.language_models import BaseChatModel

from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import ModelChoice, Settings
from shopperbuddy.models import ModelRegistry, UnknownModel

CHOICES = (
    ModelChoice("fake-a", "Model A", "openrouter"),
    ModelChoice("fake-b", "Model B", "openrouter"),
    ModelChoice("demo", "Demo model", "demo"),
)


def settings(key: str | None = "k", choices: tuple[ModelChoice, ...] = CHOICES) -> Settings:
    return Settings(
        model_name="start/model",
        model_base_url="http://localhost:0",
        system_prompt="x",
        iteration_limit=14,
        threads_path=Path("t"),
        app_path=Path("a"),
        model_api_key=key,
        model_choices=choices,
    )


def passing() -> ScriptedChatModel:
    return ScriptedChatModel(script=["ok", tool_call("ping", {})])


def registry(
    kind: str = "openrouter", factory: dict[str, BaseChatModel] | None = None, key: str | None = "k"
) -> tuple[ModelRegistry, ScriptedChatModel]:
    start = ScriptedChatModel(script=["start"])
    models = factory or {}
    reg = ModelRegistry(
        settings(key),
        start,
        kind,  # type: ignore[arg-type]
        lambda choice, max_retries=None: models.get(choice.id) or passing(),
    )
    return reg, start


def test_start_model_shows_as_active_even_when_not_on_the_list() -> None:
    reg, start = registry()
    assert reg.current() == (start, "openrouter")
    active = reg.active()
    assert (active.id, active.label, active.backend) == ("start/model", "start/model", "openrouter")


def test_start_model_label_comes_from_a_matching_choice() -> None:
    reg = ModelRegistry(
        settings(choices=(ModelChoice("start/model", "Start", "openrouter"),)),
        ScriptedChatModel(script=[]),
        "openrouter",
        lambda choice, max_retries=None: passing(),
    )
    assert reg.active().label == "Start"


def test_demo_start_model_has_id_demo_and_label_demo_model() -> None:
    reg = ModelRegistry(
        settings(None, choices=()), DemoChatModel(catalog=load_catalog()), "demo", lambda c, max_retries=None: passing()
    )
    active = reg.active()
    assert (active.id, active.label, active.backend) == ("demo", "Demo model", "demo")


def test_switch_makes_the_checked_model_active() -> None:
    reg, _ = registry()
    result = asyncio.run(reg.switch("fake-b"))
    assert result.ok
    assert (reg.active().id, reg.active().label) == ("fake-b", "Model B")
    assert reg.current()[1] == "openrouter"


def test_failed_check_leaves_the_active_model_unchanged() -> None:
    reg, start = registry(factory={"fake-b": ScriptedChatModel(script=["ok", "no tools"])})
    before = reg.active()
    result = asyncio.run(reg.switch("fake-b"))
    assert (result.ok, result.reason) == (False, "no_tool_call")
    assert reg.active() == before
    assert reg.current()[0] is start


def test_switch_to_unknown_id_raises() -> None:
    reg, _ = registry()
    with pytest.raises(UnknownModel):
        asyncio.run(reg.switch("not-listed"))


def test_demo_choice_skips_the_check() -> None:
    built = ScriptedChatModel(script=[])  # a check would run out of script and fail
    reg, _ = registry(factory={"demo": built})
    result = asyncio.run(reg.switch("demo"))
    assert result.to_json() == {
        "ok": True,
        "text_ok": True,
        "tools_ok": True,
        "latency_ms": 0,
        "reason": "ok",
    }
    assert reg.current() == (built, "demo")
    assert (reg.active().id, reg.active().backend) == ("demo", "demo")


def test_openrouter_choice_without_a_key_fails_with_no_key_and_builds_nothing() -> None:
    reg = ModelRegistry(
        settings(None), ScriptedChatModel(script=[]), "demo", lambda c, max_retries=None: pytest.fail("built")
    )
    result = asyncio.run(reg.switch("fake-a"))
    assert (result.ok, result.reason) == (False, "no_key")
    assert reg.active().id == "demo"


def test_active_model_is_rebuilt_with_the_default_retries_after_the_check() -> None:
    builds: list[tuple[str, int | None, ScriptedChatModel]] = []

    def factory(choice: ModelChoice, max_retries: int | None = None) -> BaseChatModel:
        model = passing()
        builds.append((choice.id, max_retries, model))
        return model

    reg = ModelRegistry(settings(), ScriptedChatModel(script=[]), "openrouter", factory)
    assert asyncio.run(reg.switch("fake-b")).ok
    assert [(i, r) for i, r, _ in builds] == [("fake-b", 0), ("fake-b", None)]
    assert reg.current()[0] is builds[1][2]
