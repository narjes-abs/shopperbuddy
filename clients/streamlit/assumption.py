"""Assumption mode at the ask bar: a 3-stop slider over the stored `assumption_level` (UX 05, MVP 09)."""

from __future__ import annotations

import httpx
import streamlit as st
from api_client import API_DOWN, ApiClient

ASK_MORE = "Ask me more"
BALANCED = "Balanced"
JUST_PICK = "Just pick"
LINES = {
    ASK_MORE: "I check with you before I save anything I'm not sure of.",
    BALANCED: "I ask when I'm unsure or when it changes your total.",
    JUST_PICK: "I rarely ask and use only the discounts you saved.",
}
FACE = "Profiling level"
STORED = {ASK_MORE: 1, BALANCED: 3, JUST_PICK: 5}


def mode_for(level: int) -> str:
    """Levels 1 and 2 read as Ask me more, 3 as Balanced, 4 and 5 as Just pick."""
    if level <= 2:
        return ASK_MORE
    return BALANCED if level == 3 else JUST_PICK


def level_for(mode: str) -> int:
    return STORED[mode]


def render_control(client: ApiClient) -> None:
    """The popover above the ask bar: "Profiling level" on its face, a 3-stop slider inside.

    The slider's title is the line for the chosen stop. Moving it saves on the profile (applies
    from the next answer). With the API down it draws nothing.
    """
    try:
        current = mode_for(client.get_profile()["assumption_level"])
    except httpx.HTTPError:
        return
    with st.popover(f"{FACE} ⌄", key="assumption-mode", help="How much I ask"):
        # No widget key: the slider follows the stored level each run instead of keeping its own state.
        with st.container(key="assumption-level"):
            chosen = st.select_slider(LINES[current], options=list(LINES), value=current)
        if chosen != current:
            try:
                client.put_profile(assumption_level=level_for(chosen))
            except httpx.HTTPError:
                st.error(API_DOWN)
                return
            st.rerun()
