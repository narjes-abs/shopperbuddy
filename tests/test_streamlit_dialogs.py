"""Details and Settings dialogs: AppTest through the live test API, plus the pure helpers."""

from __future__ import annotations

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from dialogs import breakdown_html, details_html
from test_streamlit_app import ask_sony, button_labels, click, page_text, run_app
from test_streamlit_cards import deal


def deal_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    at = ask_sony(run_app(api_url, monkeypatch))
    return click(at, "No discounts")


def chat_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """The header (with the menu) shows once a conversation has started."""
    at = run_app(api_url, monkeypatch)
    return at.chat_input[0].set_value("hello").run()


def test_how_is_it_calculated_opens_details_with_breakdown(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(deal_page(api_url, monkeypatch), "How is this calculated? ›")
    assert not at.exception
    text = page_text(at)
    for line in ("Price at AudioHub", "Shipping", "€268.99"):
        assert line in text


def test_details_on_first_compare_item_shows_why_it_fits(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("Headphones for flights under €300").run()
    assert button_labels(at).count("Details ›") == 4
    at = click(at, "Details ›")
    assert not at.exception
    text = page_text(at)
    assert "Why it fits" in text and "Best battery life in this list" in text


def test_settings_in_the_menu_opens_dialog_with_benefits_and_no_slider(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(chat_page(api_url, monkeypatch), "Settings")
    assert not at.exception
    assert not at.slider
    assert "1 = Ask me more · 5 = Assume more" not in " ".join(c.value for c in at.caption)
    assert "Student discount" in [c.label for c in at.checkbox]
    assert "Demo: scripted answers on sample data" in " ".join(c.value for c in at.caption)


def settings_body() -> None:
    """The dialog body alone. AppTest reruns the whole script on a widget change, which closes a
    real dialog; Streamlit itself reruns only the dialog fragment. So Save/Forget are tested here."""
    import os

    from api_client import ApiClient
    from dialogs import render_settings

    render_settings(ApiClient(os.environ["SHOPPERBUDDY_API_URL"]))


def settings_app(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    return AppTest.from_function(settings_body, default_timeout=30).run()


def test_save_with_student_discount_then_forget(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(api_url, monkeypatch)
    next(c for c in at.checkbox if c.label == "Student discount").check()
    at = click(at, "Save")
    saved = httpx.get(f"{api_url}/profile").json()
    assert saved["held_benefit_ids"] == ["soundshop-student"]
    # Review R1: a discount saved in Settings counts as answered, so it is not asked again.
    assert saved["benefits_answered"] is True
    assert "Student discount" not in [c.label for c in at.checkbox]
    at = click(at, "Forget Student discount")
    profile = httpx.get(f"{api_url}/profile").json()
    assert profile["held_benefit_ids"] == [] and profile["benefits_answered"] is False


@pytest.mark.parametrize("level", [1, 3, 5])
def test_save_leaves_the_assumption_level_unchanged(
    api_url: str, monkeypatch: pytest.MonkeyPatch, level: int
) -> None:
    httpx.put(f"{api_url}/profile", json={"assumption_level": level}).raise_for_status()
    at = settings_app(api_url, monkeypatch)
    assert not at.slider
    next(c for c in at.checkbox if c.label == "Student discount").check()
    click(at, "Save")
    assert httpx.get(f"{api_url}/profile").json()["assumption_level"] == level


def test_breakdown_html_signs_amounts_and_escapes() -> None:
    html = breakdown_html(
        [{"description": "<b>Coupon</b>", "amount": "-20.00"}, {"description": "Price", "amount": "10.00"}],
        "EUR",
        "-10.00",
    )
    assert "<b>Coupon</b>" not in html and "&lt;b&gt;Coupon&lt;/b&gt;" in html
    assert "-€20.00" in html and "€10.00" in html and 'class="sb-breakdown"' in html
    # The bold last row is the total, not the last breakdown step.
    assert html.endswith("<tr><td>Total cost</td><td>-€10.00</td></tr></table>")


def test_details_footer_says_sample_catalog_only_for_a_sample_card() -> None:
    assert "Prices from the sample catalog, found 20 Nov" in details_html(deal(), None)
    html = details_html({**deal(), "sample": False}, None)
    assert "sample" not in html
    assert "Prices found 20 Nov" in html


def test_details_html_lists_other_shops_escaped_and_found_date() -> None:
    card = deal()
    card["others"] = [dict(card["runner_up"], shop="<i>x</i>")]
    html = details_html(card, None)
    assert "&lt;i&gt;x&lt;/i&gt;" in html and "<i>x</i>" not in html
    assert "Prices from the sample catalog, found 20 Nov" in html
    assert "Why it fits" not in html
    assert "Why it fits" in details_html(card, "<u>r</u>") and "<u>r</u>" not in details_html(card, "<u>r</u>")


def _api_down(self: object, **fields: object) -> dict[str, object]:
    raise httpx.ConnectError("API is down")


def test_save_with_the_api_down_shows_the_friendly_error(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(api_url, monkeypatch)
    monkeypatch.setattr("api_client.ApiClient.put_profile", _api_down)
    at = click(at, "Save")
    assert not at.exception
    assert any("scripts/dev.sh" in e.value for e in at.error)


def test_forget_with_the_api_down_shows_the_friendly_error(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    httpx.put(f"{api_url}/profile", json={"held_benefit_ids": ["soundshop-student"]})
    at = settings_app(api_url, monkeypatch)
    monkeypatch.setattr("api_client.ApiClient.put_profile", _api_down)
    at = click(at, "Forget Student discount")
    assert not at.exception
    assert any("scripts/dev.sh" in e.value for e in at.error)
