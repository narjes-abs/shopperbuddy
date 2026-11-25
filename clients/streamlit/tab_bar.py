"""The bottom tab bar: Home, History, Worth a look and Settings. Each tab is a view in the URL (`view=`), so Back works."""

from __future__ import annotations

from typing import Literal

import streamlit as st

# (view, label, icon), in bar order. A conversation belongs to the Home tab.
TABS: tuple[tuple[str, str, str], ...] = (
    ("home", "Home", ":material/home:"),
    ("history", "History", ":material/history:"),
    ("offers", "Worth a look", ":material/local_offer:"),
    ("settings", "Settings", ":material/settings:"),
)
TAB_OF = {"home": "home", "chat": "home", "history": "history", "offers": "offers", "settings": "settings"}


def render_tab_bar(view: str) -> None:
    """Equal tabs; the one the view belongs to is highlighted. A tap opens that tab's view."""
    active = TAB_OF.get(view)
    with st.container(key="tab-bar", horizontal=True):
        for tab, label, icon in TABS:
            kind: Literal["primary", "secondary"] = "primary" if tab == active else "secondary"
            if st.button(label, key=f"tab-{tab}", icon=icon, type=kind, width="stretch") and tab != view:
                st.query_params.from_dict({} if tab == "home" else {"view": tab})
                st.rerun()
