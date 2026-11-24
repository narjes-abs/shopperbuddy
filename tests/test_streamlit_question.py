"""The memory question in the app (MVP 09): shown with what was assumed, answered, kept on reload.

These tests serve a live API with a scripted model, because the Demo model never asks.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
import uvicorn
from conftest import ScriptedChatModel, free_port, tool_call
from streamlit.testing.v1 import AppTest

from test_api import make_settings, route_to
from test_streamlit_app import APP, button_labels, click, page_text

from shopperbuddy.api import create_app

ASSUMED = "Wants ANC"
ARGS = {"scope": "category", "subject": "headphones", "text": ASSUMED}


@contextmanager
def serve(tmp_path: Path, script: list[Any]) -> Iterator[str]:
    app = create_app(make_settings(tmp_path), ScriptedChatModel(script=script), "demo")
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
    httpx.put(f"{url}/profile", json={"onboarding_seen": True}).raise_for_status()
    try:
        yield url
    finally:
        server.should_exit = True
        thread.join(timeout=10)


def remember(confidence: float, **more: Any) -> list[Any]:
    return [route_to("deal"), tool_call("remember", {**ARGS, "confidence": confidence, **more}), "noted"]


def app(url: str, monkeypatch: pytest.MonkeyPatch, conversation: str | None = None) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", url)
    at = AppTest.from_file(APP, default_timeout=30)
    if conversation:
        at.query_params["c"] = conversation
    return at.run()


def memories(url: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = httpx.get(f"{url}/memories").json()["items"]
    return items


def ask(at: AppTest, text: str = "I like ANC") -> AppTest:
    return at.chat_input[0].set_value(text).run()


def test_a_low_confidence_fact_shows_the_question_with_what_was_assumed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with serve(tmp_path, remember(0.3)) as url:
        at = ask(app(url, monkeypatch))
        assert not at.exception
        assert "Should I remember this?" in page_text(at)
        assert ASSUMED in page_text(at)
        assert "Always, for everything" in button_labels(at) and "Do not save" in button_labels(at)
        assert memories(url) == []


def test_tapping_a_choice_saves_the_fact_at_that_scope_and_streams_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with serve(tmp_path, remember(0.3)) as url:
        at = click(ask(app(url, monkeypatch)), "Always, for everything")
        assert not at.exception
        saved = memories(url)
        assert [(m["scope"], m["text"]) for m in saved] == [("profile", ASSUMED)]
        assert "noted" in page_text(at)
        assert "Do not save" not in button_labels(at)


def test_do_not_save_keeps_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with serve(tmp_path, remember(0.3)) as url:
        at = click(ask(app(url, monkeypatch)), "Do not save")
        assert not at.exception
        assert memories(url) == []


def test_a_reload_still_shows_the_open_question(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with serve(tmp_path, remember(0.3)) as url:
        at = ask(app(url, monkeypatch))
        reloaded = app(url, monkeypatch, at.query_params["c"])
        assert not reloaded.exception
        assert "Should I remember this?" in page_text(reloaded) and ASSUMED in page_text(reloaded)
        again = click(reloaded, "Only headphones" if "Only headphones" in button_labels(reloaded) else "For all headphones")
        assert [m["text"] for m in memories(url)] == [ASSUMED]
        assert "Should I remember this?" not in page_text(again)


def test_what_was_assumed_is_escaped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    script = [route_to("deal"), tool_call("remember", {**ARGS, "text": "<b>x</b>", "confidence": 0.3}), "ok"]
    with serve(tmp_path, script) as url:
        at = ask(app(url, monkeypatch))
        text = page_text(at)
        assert "<b>x</b>" not in text and "&lt;b&gt;x&lt;/b&gt;" in text


def test_a_confident_fact_asks_nothing(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with serve(tmp_path, remember(0.9)) as url:
        at = ask(app(url, monkeypatch))
        assert "Should I remember this?" not in page_text(at)
        assert [m["text"] for m in memories(url)] == [ASSUMED]


def test_typing_instead_of_tapping_closes_the_question_unsaved(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with serve(tmp_path, [*remember(0.3), route_to("unclear"), "fine"]) as url:
        at = ask(app(url, monkeypatch))
        at = ask(at, "never mind")
        assert not at.exception
        assert memories(url) == []


@pytest.mark.parametrize(("level", "confidence", "asks"), [(1, 0.79, True), (1, 0.8, False)])
def test_ask_me_more_asks_where_balanced_saves(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, level: int, confidence: float, asks: bool
) -> None:
    with serve(tmp_path, remember(confidence)) as url:
        at = app(url, monkeypatch).select_slider[0].set_value("Ask me more").run()
        assert httpx.get(f"{url}/profile").json()["assumption_level"] == 1
        at = ask(at)
        assert ("Should I remember this?" in page_text(at)) is asks


def test_balanced_saves_the_same_fact_silently(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    with serve(tmp_path, remember(0.5)) as url:
        at = ask(app(url, monkeypatch))
        assert "Should I remember this?" not in page_text(at)
        assert [m["text"] for m in memories(url)] == [ASSUMED]

