"""ShopperBuddy demo client: home and chat states. Talks to the HTTP API only (ADR 0001)."""

from __future__ import annotations

from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import streamlit as st
from api_client import CONVERSATION_ID, MAX_TEXT, ApiClient, api_url_from_env, reply_tokens
from cards_view import render_card
from dialogs import settings_dialog

STARTERS = {
    "Best price for a product": "Best price for Sony WH-1000XM5, delivered by Friday",
    "Help me choose": "Headphones for flights under €300",
}
PENDING_KEY = "pending_text"
PROMISE = "I find the real total cost: price, delivery, fees, your discounts."
DEMO_BADGE = "Demo model: add a key in .env for real answers"
API_DOWN = (
    "ShopperBuddy cannot reach its API right now. "
    "Start it with scripts/dev.sh, then reload this page."
)


def merge_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group history items into bubbles: consecutive assistant items become one (texts, then cards)."""
    groups: list[dict[str, Any]] = []
    for item in history:
        if not groups or groups[-1]["role"] != item["role"] or item["role"] == "shopper":
            groups.append({"role": item["role"], "texts": [], "cards": []})
        if item["text"]:
            groups[-1]["texts"].append(item["text"])
        if item["card"]:
            groups[-1]["cards"].append(item["card"])
    return groups


def render_home() -> str | None:
    """The empty-conversation screen; returns the starter text the shopper clicked, if any."""
    st.markdown(
        '<div class="sb-home"><div class="sb-orb"></div>'
        f"<h1>What are you shopping for?</h1><p>{PROMISE}</p></div>",
        unsafe_allow_html=True,
    )
    chosen = None
    for column, (label, example) in zip(st.columns(len(STARTERS)), STARTERS.items()):
        if column.button(label, key=f"starter-{label}", width="stretch"):
            chosen = example
        column.caption(f"“{example}”")
    return chosen


def main() -> None:
    st.set_page_config(page_title="ShopperBuddy", page_icon="🛒", layout="centered")
    css = (Path(__file__).parent / "theme.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)

    conversation_id = st.query_params.get("c")
    if not conversation_id or not CONVERSATION_ID.fullmatch(conversation_id):
        conversation_id = uuid4().hex
        st.query_params["c"] = conversation_id

    client = ApiClient(api_url_from_env())
    try:
        model_kind = client.health()
        history = client.history(conversation_id)
    except httpx.HTTPError:
        st.error(API_DOWN)
        st.stop()

    if model_kind == "demo":
        st.markdown(f'<span class="sb-badge sb-badge--warn">{DEMO_BADGE}</span>', unsafe_allow_html=True)

    typed = st.chat_input("Ask anything", max_chars=MAX_TEXT)
    home = st.empty()
    starter = None
    if not history and not typed:
        with home.container():
            starter = render_home()
    # A question choice sets this, then reruns: the label goes out as the shopper's next message.
    pending = typed or starter or st.session_state.pop(PENDING_KEY, None)
    if pending:
        home.empty()

    if history or pending:
        # A horizontal container keeps the gear on the header line at phone width (columns stack).
        with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
            st.markdown(
                '<div class="sb-header"><div class="sb-orb sb-orb--small"></div>ShopperBuddy'
                '<span class="sb-badge">Sample data</span></div>',
                unsafe_allow_html=True,
                width="stretch",
            )
            if st.button("⚙", key="settings-open", help="Settings", width="content"):
                settings_dialog(client)
    groups = merge_history(history)
    clicked = None
    for index, group in enumerate(groups):
        with st.chat_message("user" if group["role"] == "shopper" else "assistant"):
            for text in group["texts"]:
                st.write(text)
            # Only the newest, still unanswered question shows its choices.
            open_question = index == len(groups) - 1 and not pending
            for card_index, card in enumerate(group["cards"]):
                choice = render_card(card, f"m{index}-c{card_index}", open_question)
                clicked = clicked or choice
    if clicked:
        client.put_profile(held_benefit_ids=clicked["benefit_ids"], benefits_answered=True)
        st.session_state[PENDING_KEY] = clicked["label"]
        st.rerun()
    if pending:
        with st.chat_message("user"):
            st.write(pending)
        with st.chat_message("assistant"):
            cards: list[dict[str, Any]] = []
            st.write_stream(reply_tokens(client.send(conversation_id, pending), cards))
            # Same key scheme as the history render, so a click survives the rerun.
            for card_index, card in enumerate(cards):
                render_card(card, f"m{len(groups) + 1}-c{card_index}", True)


main()
