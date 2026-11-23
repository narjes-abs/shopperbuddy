"""UX 14: Home greets the Shopper by display name; Settings changes it."""

from __future__ import annotations

import re

import httpx
import pytest

from test_streamlit_app import page_text, run_app
from test_streamlit_dialogs import settings_app
from views import avatar_label, greeting_html

ASK = "What are you shopping for today?"


def avatar(at: object) -> str:
    return str(next(b for b in at.button if b.key == "home-settings").label)  # type: ignore[attr-defined]


def set_name(api_url: str, name: str) -> None:
    httpx.put(f"{api_url}/profile", json={"display_name": name}).raise_for_status()


def test_home_greets_by_name_and_the_avatar_shows_the_first_letter(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_name(api_url, "mia")
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert "Hi mia," in page_text(at) and ASK in page_text(at)
    assert avatar(at) == "M"


def test_home_without_a_name_has_no_greeting_and_a_person_mark(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert not re.search(r"Hi [^<>{};]*,</p>", page_text(at))
    assert ASK in page_text(at)
    assert avatar(at) == "👤"


def test_typing_a_name_in_settings_and_saving_greets_by_it(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(api_url, monkeypatch)
    field = next(t for t in at.text_input if t.key == "settings-name")
    assert field.label == "Your name" and field.value == ""
    field.set_value("Sam")
    next(b for b in at.button if b.key == "settings-save").click().run()
    assert httpx.get(f"{api_url}/profile").json()["display_name"] == "Sam"
    assert "Hi Sam," in page_text(run_app(api_url, monkeypatch))


def test_emptying_the_name_field_in_settings_clears_the_name(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    set_name(api_url, "Sam")
    at = settings_app(api_url, monkeypatch)
    field = next(t for t in at.text_input if t.key == "settings-name")
    assert field.value == "Sam"
    field.set_value("  ")
    next(b for b in at.button if b.key == "settings-save").click().run()
    assert httpx.get(f"{api_url}/profile").json()["display_name"] is None


def test_the_greeting_escapes_the_name() -> None:
    html = greeting_html("<b>x</b>")
    assert "<b>x</b>" not in html
    assert "&lt;b&gt;x&lt;/b&gt;" in html


@pytest.mark.parametrize("name, label", [(None, "👤"), ("", "👤"), ("mia", "M"), ("Émile", "É"), ("7up", "7")])
def test_avatar_label(name: str | None, label: str) -> None:
    assert avatar_label(name) == label


def test_no_greeting_html_without_a_name() -> None:
    assert greeting_html(None) == ""
    assert greeting_html("") == ""
