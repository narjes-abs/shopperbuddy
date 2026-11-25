"""Details and Settings dialogs: AppTest through the live test API, plus the pure helpers."""

from __future__ import annotations

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from dialogs import breakdown_html
from test_streamlit_app import ask_sony, button_labels, click, page_text, run_app


def deal_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    at = ask_sony(run_app(api_url, monkeypatch))
    return click(at, "No discounts")


def chat_page(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    """The header (with the menu) shows once a conversation has started."""
    at = run_app(api_url, monkeypatch)
    return at.chat_input[0].set_value("hello").run()


def test_how_is_it_calculated_opens_the_product_page_with_the_breakdown(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(deal_page(api_url, monkeypatch), "How is this calculated? ›")
    assert not at.exception
    text = page_text(at)
    assert at.query_params["view"] == "product"
    for line in ("Price at AudioHub", "Shipping", "€268.99"):
        assert line in text


def test_a_tap_on_a_compare_tile_opens_that_products_page(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    at.chat_input[0].set_value("Headphones for flights under €300").run()
    tiles = [b.label for b in at.button if str(b.key).startswith("tile-")]
    assert len(tiles) == 4 and all(label.startswith("Open ") for label in tiles)
    assert "Details ›" not in button_labels(at)
    at = click(at, tiles[0])
    assert not at.exception
    assert at.query_params["view"] == "product" and "How the total is made" in page_text(at)


def test_the_settings_tab_lists_only_the_shoppers_own_entries_and_no_slider(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = click(chat_page(api_url, monkeypatch), "Settings")
    assert not at.exception
    assert not at.slider and not at.checkbox  # no catalog list of shop offers
    text = " ".join(str(m.value) for m in at.markdown)
    for heading in ("Banks", "Memberships and cards", "Contracts"):
        assert f'<div class="sb-section">{heading}</div>' in text
    assert [t.placeholder for t in at.text_input if str(t.key).startswith("settings-new-")] == [
        "e.g. Revolut", "e.g. PAYBACK, Amazon Prime", "e.g. Telekom mobile",
    ]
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


def add_entry(at: AppTest, key: str, text: str) -> AppTest:
    at = next(t for t in at.text_input if t.key == f"settings-new-{key}").set_value(text).run()
    return next(b for b in at.button if b.key == f"settings-add-{key}").click().run()


def test_add_waits_for_save_then_a_chip_removes_it(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = add_entry(settings_app(api_url, monkeypatch), "bank_providers", "Revolut")
    assert "Revolut ✕" in [b.label for b in at.button]
    assert "Unsaved changes" in " ".join(c.value for c in at.caption)
    assert httpx.get(f"{api_url}/profile").json()["bank_providers"] == []
    at = click(at, "Save")
    assert httpx.get(f"{api_url}/profile").json()["bank_providers"] == ["Revolut"]
    assert next(b for b in at.button if b.key == "settings-save").disabled
    at = click(at, "Revolut ✕")
    at = click(at, "Save")
    assert httpx.get(f"{api_url}/profile").json()["bank_providers"] == []


@pytest.mark.parametrize("level", [1, 3, 5])
def test_save_leaves_the_assumption_level_unchanged(
    api_url: str, monkeypatch: pytest.MonkeyPatch, level: int
) -> None:
    httpx.put(f"{api_url}/profile", json={"assumption_level": level}).raise_for_status()
    at = add_entry(settings_app(api_url, monkeypatch), "memberships", "PAYBACK")
    assert not at.slider
    click(at, "Save")
    profile = httpx.get(f"{api_url}/profile").json()
    assert profile["assumption_level"] == level and profile["memberships"] == ["PAYBACK"]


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


def _api_down(self: object, **fields: object) -> dict[str, object]:
    raise httpx.ConnectError("API is down")


def test_save_with_the_api_down_shows_the_friendly_error(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = add_entry(settings_app(api_url, monkeypatch), "contracts", "Telekom mobile")
    monkeypatch.setattr("api_client.ApiClient.put_profile", _api_down)
    at = click(at, "Save")
    assert not at.exception
    assert any("scripts/dev.sh" in e.value for e in at.error)


# --- Model (developer) section, UX 24 ---


def all_text(at: AppTest) -> str:
    """Markdown, captions and the success and error boxes."""
    parts = [*at.markdown, *at.caption, *at.success, *at.error]
    return " ".join(str(p.value) for p in parts)


def model_radio(at: AppTest):  # type: ignore[no-untyped-def]
    return next(r for r in at.radio if r.label == "Model")


def test_panel_off_settings_has_no_model_section(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(api_url, monkeypatch)
    assert "Model (developer)" not in all_text(at)
    assert "Check and switch" not in button_labels(at)


def test_panel_on_settings_shows_active_model_and_one_option_per_choice(
    panel_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(panel_api_url, monkeypatch)
    assert not at.exception
    text = all_text(at)
    assert "Model (developer)" in text and "Active: Start model" in text
    radio = model_radio(at)
    assert list(radio.options) == ["Start model", "Passing model", "Failing model"]
    assert radio.value == "Start model"


def test_check_and_switch_to_the_passing_model_switches(
    panel_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(panel_api_url, monkeypatch)
    model_radio(at).set_value("Passing model")
    at = click(at, "Check and switch")
    assert "Switched to Passing model." in all_text(at)
    assert "Active: Passing model" in all_text(at)
    assert httpx.get(f"{panel_api_url}/health").json()["model_id"] == "pass-model"


def test_failed_check_says_why_and_keeps_the_active_model(
    panel_api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = settings_app(panel_api_url, monkeypatch)
    model_radio(at).set_value("Failing model")
    at = click(at, "Check and switch")
    assert "Not switched: no_tool_call." in all_text(at)
    assert model_radio(at).value == "Start model"
    assert httpx.get(f"{panel_api_url}/models").json()["active"]["id"] == "start-model"
