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


def test_the_settings_tab_opens_settings_and_home_has_no_settings_button(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    at = run_app(api_url, monkeypatch)
    assert not [b for b in at.button if b.key == "home-settings"]
    at = next(b for b in at.button if b.key == "tab-settings").click().run()
    assert not at.exception and at.query_params["view"] == "settings"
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
    assert [b.key for b in at.button if b.key == "tab-settings"] == ["tab-settings"]


def test_home_chips_live_in_the_bottom_block_so_content_never_scrolls_under_them() -> None:
    """The page has one scroller (stMain). The chips are drawn in Streamlit's bottom block, which sticks to the
    bottom edge, so content ends above them without any fixed heights."""
    from pathlib import Path

    root = Path(__file__).resolve().parents[1] / "clients" / "streamlit"
    app = (root / "app.py").read_text()
    bottom = app.split("with st.bottom:", 1)[1].split("st.chat_input(", 1)[0]
    assert "render_chips(client)" in bottom
    css = (root / "header.css").read_text()
    assert "position: fixed" not in css.split(".st-key-home-chips {", 1)[1].split("}", 1)[0]
    assert "--sb-chips-h" not in css and "padding-bottom: calc(var(--sb-bar-h)" not in css


def test_small_controls_share_one_shape_and_a_tap_height_from_a_hit_area() -> None:
    """Chips and picker buttons hug their text like the recent-chat cards; 40px comes from a hit area, not padding."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split(':is(.st-key-home-chips button, [data-testid="stBottom"] [data-testid="stPopoverButton"], .st-key-settings-save-row button, [class*="st-key-settings-forget-memory-"] button, .st-key-pick-confirm button, [class*="st-key-pick-m"] button, .st-key-search-more button, [class*="st-key-settings-chips-"] button, [class*="st-key-settings-add-row-"] button, [class*="st-key-settings-suggestion-"] button, [class*="st-key-setting-"] button) {', 1)[1]
    rule = rule.split("}", 1)[0]
    assert "padding: var(--sb-size-pad-compact);" in rule and "border-radius: var(--sb-radius-control);" in rule
    hit = css.split('[class*="st-key-setting-"] button)::after {', 1)[1].split("}", 1)[0]
    assert "height: max(100%, var(--sb-tap));" in hit
    assert "--sb-tap: var(--sb-size-tap);" in css
    tokens = (Path(__file__).resolve().parents[1] / "design" / "tokens.json").read_text()
    assert '"tap": "max(40px,' in tokens


def test_home_heading_hides_streamlits_anchor_link_so_the_text_stays_centred() -> None:
    """The invisible anchor after the heading text takes width and pulls the last line off centre."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    rule = css.split('.sb-home h1 [data-testid="stHeaderActionElements"] {', 1)[1].split("}", 1)[0]
    assert "display: none;" in rule


def test_home_top_part_sticks_and_buddy_shrinks_with_the_scroll() -> None:
    """The top part (bar, Buddy, heading, recent chats) and the chat header stick to the top; Buddy shrinks on a
    scroll timeline and jumps without in-between sizes when the shopper asks for reduced motion."""
    from pathlib import Path

    css = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "header.css").read_text()
    sticky = css.split('[data-testid="stLayoutWrapper"]:has(> .st-key-sb-header-row) {', 1)[1].split("}", 1)[0]
    assert '[data-testid="stLayoutWrapper"]:has(> .st-key-home-top),' in css
    assert "position: sticky;" in sticky and "top: 0;" in sticky
    timeline = css.split("@supports (animation-timeline: scroll()) {", 1)[1].split("\n}", 1)[0]
    assert "animation-timeline: scroll(nearest block);" in timeline
    reduced = css.split("@media (prefers-reduced-motion: reduce) {", 1)[1].split("\n}", 1)[0]
    assert "steps(1, end)" in reduced
    assert "@keyframes sb-buddy-shrink" in css


def test_home_buddy_sits_in_the_top_bar() -> None:
    from pathlib import Path

    source = (Path(__file__).resolve().parents[1] / "clients" / "streamlit" / "app.py").read_text()
    bar = source.split('st.container(key="home-header"', 1)[1].split("st.html(", 1)[0]
    assert "sb-home-buddy" in bar and "home-settings" not in source
