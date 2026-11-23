"""UX 04: the Home start screen: headline, promise line, avatar button, chips."""

from __future__ import annotations

import httpx
import pytest

from api_client import ApiClient
from test_streamlit_app import CHIPS, ask_sony, chip_labels, click, page_text, run_app

PROMISE = "I find the real total cost: price, delivery, fees, your discounts."


def test_home_shows_the_headline_and_the_four_chips(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_app(api_url, monkeypatch)
    assert "What are you shopping for today?" in page_text(at)
    assert chip_labels(at) == CHIPS


def test_promise_line_is_there_without_a_conversation_and_gone_with_one(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    assert PROMISE in page_text(run_app(api_url, monkeypatch))
    ask_sony(run_app(api_url, monkeypatch))
    home_again = run_app(api_url, monkeypatch)
    assert "What are you shopping for today?" in page_text(home_again)
    assert PROMISE not in page_text(home_again)


def test_avatar_button_opens_settings(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = run_app(api_url, monkeypatch)
    button = next(b for b in at.button if b.key == "home-settings")
    assert button.help == "Settings"
    at = button.click().run()
    assert not at.exception
    assert any("scripted answers" in str(c.value) for c in at.caption)


def test_with_the_suggestions_call_failing_there_is_no_chip_and_no_exception(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    def down(self: ApiClient) -> list[dict[str, str]]:
        raise httpx.ConnectError("down")

    monkeypatch.setattr(ApiClient, "suggestions", down, raising=False)
    at = run_app(api_url, monkeypatch)
    assert not at.exception
    assert chip_labels(at) == []
    assert "What are you shopping for today?" in page_text(at)
    assert [b.key for b in at.button if b.key == "home-settings"] == ["home-settings"]


def test_phone_home_scroll_area_ends_above_the_fixed_chip_rows() -> None:
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split('stMainBlockContainer"]:has(.st-key-home-chips) {', 1)[1].split("}", 1)[0]
    assert "max-height: calc(100dvh - var(--sb-bar-h) - var(--sb-chips-h));" in rule
    assert "overflow-y: auto;" in rule and "--sb-chips-h:" in css


def test_phone_home_scroll_box_is_not_given_the_bar_height_as_bottom_padding_again() -> None:
    """The bar-height padding is for wide screens; at phone width the box already ends above the chips,
    so the same padding would leave an empty band below the last card."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    wide = css.split("@media (min-width: 481px) {", 1)[1].split("\n}", 1)[0]
    assert "padding-bottom: calc(var(--sb-bar-h) + 6px)" in wide
    outside = css.replace(wide, "")
    assert "padding-bottom: calc(var(--sb-bar-h) + 6px)" not in outside


def test_home_heading_hides_streamlits_anchor_link_so_the_text_stays_centred() -> None:
    """The invisible anchor after the heading text takes width and pulls the last line off centre."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split('.sb-home h1 [data-testid="stHeaderActionElements"] {', 1)[1].split("}", 1)[0]
    assert "display: none;" in rule
