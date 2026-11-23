"""UX 15: the onboarding slides, name field and Get started (AppTest through the live test API)."""

from __future__ import annotations

import re

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from conftest import free_port
import mascot
from mascot import MascotState
from onboarding import BADGE_SIZE, SLIDES, slides_html
from test_streamlit_app import APP, page_text, run_app
from test_streamlit_dialogs import settings_app
from views import route

ASK = "What are you shopping for today?"


def html_text(at: AppTest) -> str:
    return " ".join(str(h.proto.body) for h in at.get("html"))


def whole_page(at: AppTest) -> str:
    return page_text(at) + " " + html_text(at)


def profile(api_url: str) -> dict[str, object]:
    body: dict[str, object] = httpx.get(f"{api_url}/profile").json()
    return body


def start(at: AppTest, name: str = "") -> AppTest:
    if name:
        next(t for t in at.text_input if t.key == "onboarding-name").set_value(name)
    return next(b for b in at.button if b.key == "onboarding-start").click().run()


def test_a_fresh_profile_shows_the_slides_the_name_field_and_get_started(
    fresh_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(fresh_api_url, monkeypatch)
    assert not at.exception
    text = whole_page(at)
    for phrase in ("Know the real", "total", "Choose without the", "stress", "Tell me", "once"):
        assert phrase in text
    assert [t.label for t in at.text_input if t.key == "onboarding-name"] == [
        "What should I call you? (optional)"
    ]
    labels = [b.label for b in at.button]
    assert "Get started" in labels and "Skip" not in labels
    assert ASK not in text


def test_get_started_with_a_name_opens_home_with_the_greeting(
    fresh_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = start(run_app(fresh_api_url, monkeypatch), "Mia")
    assert not at.exception
    assert "Hi Mia," in page_text(at) and ASK in page_text(at)
    saved = profile(fresh_api_url)
    assert saved["onboarding_seen"] is True and saved["display_name"] == "Mia"


def test_get_started_with_an_empty_field_opens_home_without_a_greeting(
    fresh_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = start(run_app(fresh_api_url, monkeypatch), "   ")
    assert ASK in page_text(at)
    assert not re.search(r"Hi [^<>{};]*,</p>", page_text(at))
    saved = profile(fresh_api_url)
    assert saved["onboarding_seen"] is True and saved["display_name"] is None


def test_a_fresh_page_after_get_started_opens_home(
    fresh_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    start(run_app(fresh_api_url, monkeypatch))
    again = run_app(fresh_api_url, monkeypatch)
    assert ASK in page_text(again)
    assert "Get started" not in [b.label for b in again.button]


def test_a_view_in_the_url_waits_until_the_intro_is_seen(
    fresh_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", fresh_api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "history"
    at.run()
    labels = [b.label for b in at.button]
    assert "Get started" in labels and "New chat" not in labels


def test_show_intro_again_in_settings_shows_the_slides(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert ASK in page_text(run_app(api_url, monkeypatch))
    at = settings_app(api_url, monkeypatch)
    next(b for b in at.button if b.key == "settings-intro").click().run()
    assert profile(api_url)["onboarding_seen"] is False
    again = run_app(api_url, monkeypatch)
    assert "Get started" in [b.label for b in again.button]
    assert ASK not in whole_page(again)


def test_with_the_api_down_the_error_shows_and_no_get_started(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    at = run_app(f"http://127.0.0.1:{free_port()}", monkeypatch)
    assert any("scripts/dev.sh" in e.value for e in at.error)
    assert "Get started" not in [b.label for b in at.button]


def test_the_slides_hold_no_digit_euro_sign_or_percent() -> None:
    texts = " ".join(f"{s.before} {s.pill} {s.after} {s.line}" for s in SLIDES)
    assert len(SLIDES) == 3
    assert not re.search(r"[0-9€%]", texts)
    assert not re.search(r"[0-9€%]", re.sub(r"<[^>]*>", " ", slides_html(["Student discount"])))


def test_the_third_slide_lists_the_profile_discounts_escaped() -> None:
    html = slides_html(["Student discount", "<b>x</b>"])
    assert "Student discount" in html
    assert "<b>x</b>" not in html and "&lt;b&gt;x&lt;/b&gt;" in html


def test_each_slide_badge_is_buddy_in_its_own_state_through_the_mascot_module() -> None:
    html = slides_html([])
    slots = re.findall(r'<div class="sb-mascot-slot">(.*?)</div>', html)
    assert len(slots) == 3
    assert [re.search(r"buddy--(\w+)", slot).group(1) for slot in slots] == ["deal", "comparing", "asking"]  # type: ignore[union-attr]


def test_the_slides_only_pass_a_state_and_a_size_to_the_mascot_render(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    calls: list[tuple[object, ...]] = []

    def spy(*args: object, **kwargs: object) -> str:
        calls.append((*args, *kwargs.items()))
        return "<svg></svg>"

    monkeypatch.setattr(mascot, "render", spy)
    slides_html([])
    assert calls == [
        (MascotState.FOUND_DEAL, BADGE_SIZE),
        (MascotState.COMPARING, BADGE_SIZE),
        (MascotState.ASKING, BADGE_SIZE),
    ]


def test_the_fresh_page_draws_the_three_badges(fresh_api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    body = whole_page(run_app(fresh_api_url, monkeypatch))
    assert re.findall(r'class="buddy buddy--(\w+)"', body) == ["deal", "comparing", "asking"]


def test_route_shows_onboarding_over_any_url_until_the_intro_is_seen() -> None:
    assert route({"view": "history"}, False, False) == "onboarding"
    assert route({"view": "chat", "c": "abc"}, True, False) == "onboarding"
    assert route({"view": "history"}, False, True) == "history"
