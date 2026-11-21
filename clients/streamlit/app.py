"""ShopperBuddy demo client: home and chat states. Talks to the HTTP API only (ADR 0001)."""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import httpx
import streamlit as st
from api_client import CONVERSATION_ID, MAX_TEXT, ApiClient, api_url_from_env, reply_tokens

STARTERS = {
    "Best price for a product": "What is the best price for a pair of running shoes?",
    "Help me choose": "Help me choose a laptop for school.",
}
PROMISE = "I find the real total cost: price, delivery, fees, your discounts."
DEMO_BADGE = "Demo model: add a key in .env for real answers"
API_DOWN = (
    "ShopperBuddy cannot reach its API right now. "
    "Start it with scripts/dev.sh, then reload this page."
)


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
    pending = typed or starter
    if pending:
        home.empty()

    if history or pending:
        st.markdown(
            '<div class="sb-header"><div class="sb-orb sb-orb--small"></div>ShopperBuddy</div>',
            unsafe_allow_html=True,
        )
    for message in history:
        with st.chat_message("user" if message["role"] == "shopper" else "assistant"):
            st.write(message["text"])
    if pending:
        with st.chat_message("user"):
            st.write(pending)
        with st.chat_message("assistant"):
            st.write_stream(reply_tokens(client.send(conversation_id, pending)))


main()
