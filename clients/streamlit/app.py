"""ShopperBuddy demo client: home and chat states. Talks to the HTTP API only (ADR 0001)."""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx
import mascot
import streamlit as st
from api_client import API_DOWN, CONVERSATION_ID, MAX_TEXT, ApiClient, api_url_from_env, reply_tokens
from assumption import close_after_choice, render_control
from cards_view import render_card
from continue_view import MAX_ROWS, row_label
from dialogs import settings_dialog
from mascot import MascotState
from mascot_feed import TurnFeed, ended_state, watch
from views import route

PENDING_KEY = "pending_text"
MASCOT_TURN_KEY = "mascot_turn"
PROMISE = "I find the real total cost: price, delivery, fees, your discounts."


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


HISTORY_ROWS = 50
EMPTY_HISTORY = "No chats yet. Ask anything to start one."


def open_conversation(conversation_id: str) -> None:
    st.query_params.from_dict({"view": "chat", "c": conversation_id})
    st.rerun()


def render_rows(items: list[dict[str, Any]], prefix: str) -> None:
    """One full-width button per conversation; a tap opens it."""
    now = datetime.now(UTC)
    for item in items:
        if st.button(row_label(item, now), key=f"{prefix}-{item['id']}", width="stretch"):
            if prefix == "continue":
                st.query_params["c"] = item["id"]
                st.rerun()
            open_conversation(item["id"])


def render_continue(items: list[dict[str, Any]]) -> None:
    """Up to three recent conversations as buttons, with a link to all of them."""
    with st.container(key="sb-continue-head", horizontal=True, horizontal_alignment="distribute", vertical_alignment="bottom"):
        st.markdown('<div class="sb-section">Continue</div>', unsafe_allow_html=True, width="content")
        if st.button("All chats", key="home-all-chats", width="content"):
            st.query_params["view"] = "history"
            st.rerun()
    render_rows(items, "continue")


def render_chips(client: ApiClient) -> str | None:
    """The suggestion chips above the ask bar; the text of the one tapped. No chips if the call fails."""
    try:
        items = client.suggestions()
    except httpx.HTTPError:
        return None
    chosen = None
    with st.container(key="home-chips", horizontal=True, vertical_alignment="center"):
        if items:
            st.markdown('<span class="sb-try">Try</span>', unsafe_allow_html=True, width="content")
        for item in items:
            if st.button(item["label"], key=f"chip-{item['id']}", width="content"):
                chosen = item["text"]
    return chosen


def render_history(client: ApiClient, came_from: str) -> None:
    """The All chats page: back arrow, New chat, then up to 50 rows, newest first."""
    with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
        if st.button("←", key="nav-back", help="Back", width="content"):
            if CONVERSATION_ID.fullmatch(came_from):
                open_conversation(came_from)
            go_home()
        st.markdown('<div class="sb-header">All chats</div>', unsafe_allow_html=True, width="stretch")
    if st.button("New chat", key="history-new-chat", type="primary", width="stretch"):
        go_home()
    try:
        items = client.conversations(HISTORY_ROWS)
    except httpx.HTTPError:
        st.error(API_DOWN)
        return
    if not items:
        st.markdown(f'<div class="sb-empty">{EMPTY_HISTORY}</div>', unsafe_allow_html=True)
        return
    render_rows(items, "history-row")


def render_home(client: ApiClient) -> str | None:
    """The start screen; returns the chip text the shopper tapped, if any."""
    try:
        recent = client.conversations(MAX_ROWS)
    except httpx.HTTPError:
        recent = []
    with st.container(key="home-header", horizontal=True, horizontal_alignment="right"):
        if st.button("Settings", key="home-settings", help="Settings", width="content"):
            st.session_state["open_settings"] = True
            st.rerun()
    # The page opens at the top, so Buddy's head is never scrolled out of sight.
    st.html(
        "<script>for (const ms of [0, 300, 900, 1800])"
        " setTimeout(() => document.querySelector('.stMain')?.scrollTo(0, 0), ms)</script>",
        unsafe_allow_javascript=True,
    )
    promise = "" if recent else f"<p>{PROMISE}</p>"
    st.markdown(
        f'<div class="sb-home">{mascot.render(MascotState.GREET, 120, live=True)}'
        f"<h1>What are you shopping for today?</h1>{promise}</div>",
        unsafe_allow_html=True,
    )
    if recent:
        render_continue(recent)
    return render_chips(client)


def go_home() -> None:
    st.query_params.clear()
    st.rerun()


def render_header(client: ApiClient, model_kind: str, state: MascotState) -> None:
    """Back arrow, title pill, menu. A horizontal container keeps them on one line at phone width."""
    with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
        if st.button("←", key="nav-back", help="Back", width="content"):
            go_home()
        demo = '<span class="sb-badge">Demo</span>' if model_kind == "demo" else ""
        st.markdown(
            f'<div class="sb-header">{mascot.render(state, 32, live=True)}ShopperBuddy{demo}</div>',
            unsafe_allow_html=True,
            width="stretch",
        )
        # A new key per Settings open rebuilds the popover closed; Streamlit keeps a popover open otherwise.
        with st.popover("⋮", key=f"chat-menu-{st.session_state.get('menu_gen', 0)}", help="Menu"):
            if st.button("New chat", key="menu-new-chat", width="stretch"):
                go_home()
            if st.button("All chats", key="menu-all-chats", width="stretch"):
                st.query_params.from_dict({"view": "history", "from": st.query_params.get("c", "")})
                st.rerun()
            if st.button("Settings", key="menu-settings", width="stretch"):
                st.session_state["menu_gen"] = st.session_state.get("menu_gen", 0) + 1
                st.session_state["open_settings"] = True
                st.rerun()


def main() -> None:
    st.set_page_config(page_title="ShopperBuddy", page_icon="🛒", layout="centered")
    css = "".join(
        (Path(__file__).parent / name).read_text(encoding="utf-8") for name in ("theme.css", "header.css")
    )
    avatar = f'.st-key-home-settings button {{ background-image: url("{mascot.data_uri(MascotState.IDLE)}"); }}'
    st.markdown(f"<style>{css}{mascot.page_css()}{avatar}</style>", unsafe_allow_html=True)

    params = st.query_params
    requested = params.get("c", "")
    client = ApiClient(api_url_from_env())
    try:
        model_kind = client.health()
        valid = bool(CONVERSATION_ID.fullmatch(requested))
        history = client.history(requested) if valid else []
    except httpx.HTTPError:
        st.error(API_DOWN)
        st.markdown(
            f'<div class="sb-home">{mascot.render(MascotState.OOPS, 120)}</div>',
            unsafe_allow_html=True,
        )
        st.stop()

    view = route(params, bool(history))
    if view == "history":
        render_history(client, params.get("from", ""))
        st.stop()
    # Streamlit's chat input cannot hold other controls, so the mode control shares the bottom bar above it.
    with st.bottom:
        render_control(client)
        typed = st.chat_input("Ask anything", max_chars=MAX_TEXT)
    close_after_choice()
    home = st.empty()
    starter = None
    if view == "home" and not typed:
        history = []
        for stale in ("c", "view", "from"):  # Home carries no conversation
            params.pop(stale, None)
        with home.container():
            starter = render_home(client)
    # A question choice sets this, then reruns: the label goes out as the shopper's next message.
    pending = typed or starter or st.session_state.pop(PENDING_KEY, None)
    if view == "home" and pending:
        # The first message creates the conversation and moves to the chat view.
        history = []
        requested = uuid4().hex
        params["view"] = "chat"
        params["c"] = requested
        view = "chat"
    conversation_id = requested
    if pending:
        home.empty()

    groups = merge_history(history)
    # Each reply's avatar shows the state it ended in; the header follows the newest one.
    last = len(groups) - 1
    ended = [ended_state(g, newest=i == last and not pending) for i, g in enumerate(groups)]
    header_state = ended[-1] if ended and not pending else MascotState.IDLE
    # The page runtime installs once and keeps the live copies in step (mascot module).
    # Opening the app greets once (home or a reopened conversation), then rests.
    st.html(mascot.runtime_html(header_state), unsafe_allow_javascript=True)
    if view == "chat":
        render_header(client, model_kind, header_state)
    if st.session_state.pop("open_settings", False):
        settings_dialog(client, model_kind)
    clicked = None
    for index, group in enumerate(groups):
        if group["role"] == "shopper":
            message = st.chat_message("user")
        else:
            # The newest reply's avatar follows the live state; older ones keep theirs.
            follows_live = index == last and not pending
            avatar = mascot.data_uri(ended[index], live=follows_live)
            message = st.chat_message("assistant", avatar=avatar)
        with message:
            for text in group["texts"]:
                st.write(text)
            # Only the newest, still unanswered question shows its choices.
            open_question = index == len(groups) - 1 and not pending
            for card_index, card in enumerate(group["cards"]):
                choice = render_card(card, f"m{index}-c{card_index}", open_question)
                clicked = clicked or choice
    if clicked:
        try:
            client.put_profile(held_benefit_ids=clicked["benefit_ids"], benefits_answered=True)
        except httpx.HTTPError:
            st.error(API_DOWN)
            st.stop()
        st.session_state[PENDING_KEY] = clicked["label"]
        st.rerun()
    if pending:
        with st.chat_message("user"):
            st.write(pending)
        with st.chat_message("assistant", avatar=mascot.data_uri(MascotState.THINKING, live=True)):
            live = st.empty()
            feed = TurnFeed()
            turn = st.session_state.get(MASCOT_TURN_KEY, 0) + 1
            st.session_state[MASCOT_TURN_KEY] = turn
            told: list[MascotState] = []

            def tell(states: list[MascotState]) -> None:
                told.extend(states)
                live.html(mascot.feed_html(turn, told, feed.badge), unsafe_allow_javascript=True)

            tell([MascotState.THINKING])
            cards: list[dict[str, Any]] = []
            events = watch(client.send(conversation_id, pending), feed, tell)
            st.write_stream(reply_tokens(events, cards))
            # Same key scheme as the history render, so a click survives the rerun.
            for card_index, card in enumerate(cards):
                render_card(card, f"m{len(groups) + 1}-c{card_index}", True)


main()
