"""Assumption mode at the ask bar: two steps over the stored `assumption_level` (UX 05)."""

from __future__ import annotations

import httpx
import streamlit as st
from api_client import API_DOWN, ApiClient

BALANCED = "Balanced"
JUST_PICK = "Just pick"
LINES = {
    BALANCED: "I ask when the answer changes your total.",
    JUST_PICK: "I skip questions and use only the discounts you saved.",
}
CLOSE_KEY = "assumption_close"
CLOSE_SCRIPT = (
    "<script>for (const ms of [0, 150, 400]) setTimeout(() => document.querySelectorAll("
    "'.st-key-assumption-mode [data-testid=\"stPopoverButton\"][aria-expanded=\"true\"]')"
    ".forEach((b) => b.click()), ms)</script>"
)
STORED = {BALANCED: 3, JUST_PICK: 5}


def mode_for(level: int) -> str:
    """Levels 1-3 read as Balanced; 4 and 5 as Just pick."""
    return BALANCED if level <= STORED[BALANCED] else JUST_PICK


def level_for(mode: str) -> int:
    return STORED[mode]


def close_after_choice() -> None:
    """Streamlit keeps a popover open across a rerun; this closes it once a choice was saved.
    Call it outside the bottom bar."""
    if st.session_state.pop(CLOSE_KEY, False):
        st.html(CLOSE_SCRIPT, unsafe_allow_javascript=True)


def render_control(client: ApiClient) -> None:
    """The popover above the ask bar: the current mode on its face, both choices inside.

    Choosing saves on the profile (applies from the next answer). With the API down it draws nothing.
    """
    try:
        current = mode_for(client.get_profile()["assumption_level"])
    except httpx.HTTPError:
        return
    with st.popover(f"{current} ⌄", key="assumption-mode", help="How much I ask"):
        for mode, line in LINES.items():
            chosen = st.button(
                mode,
                key=f"assumption-{level_for(mode)}",
                type="primary" if mode == current else "secondary",
                width="stretch",
            )
            st.caption(line)
            if chosen and mode != current:
                try:
                    client.put_profile(assumption_level=level_for(mode))
                except httpx.HTTPError:
                    st.error(API_DOWN)
                    return
                st.session_state[CLOSE_KEY] = True
                st.rerun()
