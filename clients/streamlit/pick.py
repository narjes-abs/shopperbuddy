"""Choose → deal handoff: the product the shopper picked from a Discovery list, kept per chat until searched.

The pick comes from a "This one" button on a list tile (its catalog product id), never from reply text.
"""

from __future__ import annotations

from typing import Any, Literal

import streamlit as st

PICKS_KEY = "picks"  # {conversation_id: {"id", "name"}}: picked, not yet searched; newest last
CONFIRM = "Go with {name}?"
YES = "Yes, find the **best deal**"
NO = "Keep looking"


def picks() -> dict[str, dict[str, str]]:
    store: dict[str, dict[str, str]] = st.session_state.setdefault(PICKS_KEY, {})
    return store


def pick(conversation_id: str, product: dict[str, Any]) -> None:
    store = picks()
    store.pop(conversation_id, None)  # re-insert so the newest pick is last
    store[conversation_id] = {"id": str(product["id"]), "name": str(product["name"])}


def picked(conversation_id: str) -> dict[str, str] | None:
    return picks().get(conversation_id)


def newest() -> dict[str, str] | None:
    """The most recent pick in any chat, for Home's top suggestion."""
    store = picks()
    return next(reversed(store.values()), None)


def drop(conversation_id: str) -> None:
    picks().pop(conversation_id, None)


def deal_request(product: dict[str, str]) -> str:
    return f"Find the best deal for {product['name']}"


def render_confirm(product: dict[str, str]) -> Literal["yes", "no"] | None:
    """Buddy's one-line confirm and two stacked choices; which one was tapped, if any."""
    st.markdown(CONFIRM.format(name=product["name"]).replace("*", "\\*"))
    with st.container(key="pick-confirm"):
        if st.button(YES, key="pick-yes", width="stretch"):
            return "yes"
        if st.button(NO, key="pick-no", width="stretch"):
            return "no"
    return None
