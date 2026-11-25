"""ShopperBuddy demo client: home and chat states. Talks to the HTTP API only (ADR 0001)."""

from __future__ import annotations

import json
from contextlib import suppress
from datetime import UTC, datetime
from pathlib import Path
from collections.abc import Mapping
from typing import Any
from uuid import uuid4

import data_cache
import httpx
import mascot
import pick
import progress_view
import setting_changes
import streamlit as st
from api_client import API_DOWN, CONVERSATION_ID, MAX_TEXT, ApiClient, api_url_from_env, reply_tokens
from assumption import render_control
from cards_view import render_card
from continue_view import MAX_ROWS, distinct_by_title, row_label
from dialogs import SETTINGS_DRAFT_KEY, render_settings
from mascot import MascotState
from mascot_feed import TurnFeed, ended_state, watch
from onboarding import render_onboarding
from product_page import render_product
from tab_bar import render_tab_bar
from trend_page import render_trend
from trends_view import render_trends
from views import ASKED_KEY, PENDING_KEY, greeting_html, route

ANSWER_KEY = "answer_choice"  # (choice id, label) of a tapped memory-question choice
QUESTION_KEY = "pq"  # the open memory question keeps one widget key in the live turn and after a rerun
MASCOT_TURN_KEY = "mascot_turn"
PROMISE = "I find the real total cost: price, delivery, fees, your discounts."
ADVICE_NOTE = "General advice, not checked prices"  # under a reply no tool backs (`advice`)


def merge_history(history: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Group history items into bubbles: consecutive assistant items become one (texts, then cards).
    A bubble with general advice in it is marked `advice`."""
    groups: list[dict[str, Any]] = []
    for item in history:
        if not groups or groups[-1]["role"] != item["role"] or item["role"] == "shopper":
            groups.append({"role": item["role"], "texts": [], "cards": [], "advice": False})
        groups[-1]["advice"] = groups[-1]["advice"] or bool(item.get("advice"))
        if item["text"]:
            groups[-1]["texts"].append(item["text"])
        if item["card"]:
            groups[-1]["cards"].append(item["card"])
    return groups


HISTORY_ROWS = 50
EMPTY_HISTORY = "No chats yet. Ask anything to start one."
ONLY_HOME_CHAT = "No other chats yet. Your last chat is on Home."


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
    """The last active conversation as one compact card; the rest are on the History tab."""
    st.markdown('<div class="sb-section">Continue</div>', unsafe_allow_html=True)
    render_rows(items, "continue")


PREFILL_KEY = "prefill"  # set once by a tap: the next run writes the starter into the ask bar


def render_chips(client: ApiClient) -> None:
    """One starter per capability. A tap fills the ask bar with it; nothing is sent."""
    try:
        items = data_cache.get(client.base_url, data_cache.SUGGESTIONS, client.suggestions)
        if (chosen := pick.newest()) is not None:  # a picked product not yet searched leads the starters
            deal = {"id": "deal", "label": f"Find the **best deal** for {chosen['name']}", "text": pick.deal_request(chosen)}
            items = [deal, *(i for i in items if i["id"] != "deal")]
    except httpx.HTTPError:
        return
    with st.container(key="home-chips"):
        for item in items:
            if st.button(item["label"], key=f"chip-{item['id']}", width="stretch"):
                st.session_state[PREFILL_KEY] = item
    if (prefill := st.session_state.pop(PREFILL_KEY, None)) is not None:
        st.html(prefill_script(prefill["text"]), unsafe_allow_javascript=True)


VIEW_IDS = ("p", "t", "c")  # the query params that make a page a different page of the same view


def view_key(view: str, params: Mapping[str, str]) -> str:
    """Which page this is: the view plus the product, trend or conversation it shows."""
    return "|".join([view, *(f"{k}={params.get(k, '')}" for k in VIEW_IDS)])


def scroll_script(key: str, to_end: bool) -> str:
    """Open a new page at its top (a chat at its newest message); a rerun of the same page keeps its scroll.

    `.stMain` is the one page scroller and keeps its offset across reruns, so without this a page opened
    from a long chat starts where the chat was scrolled to."""
    target = "m.scrollHeight" if to_end else "0"
    return (
        "<script>(() => { const key = " + json.dumps(key) + ";"
        " if (window.sbPageKey === key) return; window.sbPageKey = key;"
        " for (const ms of [0, 300, 900, 1800]) setTimeout(() => {"
        " const m = document.querySelector('.stMain'); if (window.sbPageKey === key) m?.scrollTo(0, " + target + "); }, ms);"
        " })()</script>"
    )


def prefill_script(text: str) -> str:
    """Write `text` into Streamlit's chat input as if typed (React reads the native setter plus an input event),
    then put the cursor at its end."""
    return (
        "<script>(() => { const text = " + json.dumps(text) + ";"
        " const put = (tries) => { const box = document.querySelector('[data-testid=\"stChatInputTextArea\"]');"
        " if (!box) { if (tries) setTimeout(() => put(tries - 1), 100); return; }"
        " Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, 'value').set.call(box, text);"
        " box.dispatchEvent(new Event('input', { bubbles: true }));"
        " box.focus(); box.setSelectionRange(text.length, text.length); };"
        " put(20); })()</script>"
    )


def render_history(client: ApiClient) -> None:
    """The History tab: New chat, then every chat but the last active one (that one is on Home), one row per
    title, newest first."""
    page_header("History")
    if st.button("New chat", key="history-new-chat", type="primary", width="stretch"):
        go_home()
    try:
        every = distinct_by_title(chat_list(client))
    except httpx.HTTPError:
        st.error(API_DOWN)
        return
    items = every[1:]
    if every and not items:
        st.markdown(f'<div class="sb-empty">{ONLY_HOME_CHAT}</div>', unsafe_allow_html=True)
        return
    if not items:
        st.markdown(
            f'<div class="sb-home">{mascot.render(MascotState.IDLE, 120)}'
            f'<div class="sb-empty">{EMPTY_HISTORY}</div></div>',
            unsafe_allow_html=True,
        )
        return
    render_rows(items, "history-row")


LOADING_LINE = "Getting today's deals…"


def chat_list(client: ApiClient) -> list[dict[str, Any]]:
    """The newest chats, through the page data cache (Home shows the first, History the rest)."""
    items: list[dict[str, Any]] = data_cache.get(
        client.base_url, data_cache.RECENT, lambda: client.conversations(HISTORY_ROWS)
    )
    return items


def loading_html() -> str:
    return f'<div class="sb-loading">{mascot.render(MascotState.THINKING, 120)}<p>{LOADING_LINE}</p></div>'


def render_home(client: ApiClient, name: str | None) -> None:
    """The start screen: bar, Buddy, heading and the last active chat. Offers are on the Worth a look tab."""
    try:
        recent = chat_list(client)[:MAX_ROWS]
    except httpx.HTTPError:
        recent = []
    with st.container(key="home-top"):
        # Buddy starts large under the bar and shrinks into its corner as the page scrolls (header.css).
        with st.container(key="home-header", horizontal=True, horizontal_alignment="right"):
            st.markdown(
                f'<div class="sb-home-buddy">{mascot.render(MascotState.GREET, 120, live=True)}</div>',
                unsafe_allow_html=True,
                width="content",
            )
        promise = "" if recent else f"<p>{PROMISE}</p>"
        st.markdown(
            f'<div class="sb-home">{greeting_html(name)}'
            f"<h1>What are you shopping for today?</h1>{promise}</div>",
            unsafe_allow_html=True,
        )
        if recent:
            render_continue(recent)


def render_settings_tab(client: ApiClient, model_kind: str, save_slot: Any) -> None:
    """The Settings tab: the one place for everything the shopper can set."""
    page_header("Settings")
    try:
        render_settings(client, model_kind, save_slot)
    except httpx.HTTPError:
        st.error(API_DOWN)


def page_header(title: str) -> None:
    with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
        st.markdown(f'<div class="sb-header sb-header--page">{title}</div>', unsafe_allow_html=True, width="stretch")


def render_offers(client: ApiClient) -> None:
    """The Worth a look tab: the offer banners; a tap anywhere on one opens its Details."""
    page_header("Worth a look")
    render_trends(client)


def render_more(conversation_id: str) -> None:
    """After a turn stopped at its budget: the best so far shows, and one tap asks the agent to continue."""
    if not st.session_state.get(progress_view.MORE_KEY, {}).get(conversation_id):
        return
    with st.container(key="search-more", horizontal=True, vertical_alignment="center"):
        st.caption(progress_view.BEST_SO_FAR)
        if st.button(progress_view.SEARCH_MORE, key="search-more-button"):
            st.session_state[progress_view.MORE_KEY].pop(conversation_id, None)
            st.session_state[PENDING_KEY] = progress_view.CONTINUE_TEXT
            st.rerun()


UNDONE_KEY = "undone_changes"  # change ids undone from the chat, this session


def render_setting_events(client: ApiClient, conversation_id: str) -> None:
    """What the agent changed in Settings during this chat: a line with Undo, or a suggestion to add or not."""
    events = setting_changes.recorded(conversation_id)
    if not events:
        return
    try:
        pending_ids = {s["id"] for s in client.setting_suggestions()}
    except httpx.HTTPError:
        pending_ids = set()
    undone: set[int] = st.session_state.setdefault(UNDONE_KEY, set())
    for event in events:
        if event["kind"] == "setting_changed":
            with st.container(key=f"setting-change-{event['id']}", horizontal=True, vertical_alignment="center"):
                done = " · undone" if event["id"] in undone else ""
                st.caption(setting_changes.change_line(event) + done)
                if not done and st.button("Undo", key=f"setting-undo-{event['id']}"):
                    act(client, client.undo_change, event["id"])
                    undone.add(event["id"])
                    st.rerun()
        elif event["id"] in pending_ids:
            with st.container(key=f"setting-suggest-{event['id']}"):
                st.markdown(setting_changes.suggestion_line(event, event["label"]))
                if st.button("Add", key=f"setting-accept-{event['id']}", width="stretch"):
                    act(client, client.accept_suggestion, event["id"])
                    st.rerun()
                if st.button("Not now", key=f"setting-dismiss-{event['id']}", width="stretch"):
                    act(client, client.dismiss_suggestion, event["id"])
                    st.rerun()


def act(client: ApiClient, call: Any, item_id: int) -> None:
    """One Settings action from the chat; the Settings tab reloads its lists afterwards."""
    try:
        call(item_id)
    except httpx.HTTPError:
        st.error(API_DOWN)
        st.stop()
    st.session_state.pop(SETTINGS_DRAFT_KEY, None)
    data_cache.drop(client.base_url, data_cache.OFFERS)  # offer totals follow what the shopper holds


def go_home() -> None:
    st.query_params.clear()
    st.rerun()


def render_header(client: ApiClient, model_kind: str, state: MascotState) -> None:
    """Back arrow and title pill. New chat and the chat list are the Home and History tabs."""
    with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
        if st.button("←", key="nav-back", help="Back", width="content"):
            go_home()
        demo = '<span class="sb-badge">Demo</span>' if model_kind == "demo" else ""
        st.markdown(
            f'<div class="sb-header">{mascot.render(state, 32, live=True)}ShopperBuddy{demo}</div>',
            unsafe_allow_html=True,
            width="stretch",
        )


def render_about(about: dict[str, Any], conversation_id: str) -> None:
    """"About: <name>" under the header; it opens the item's page and Back returns here."""
    trend = about.get("kind") == "trend"
    if st.button(f"About: {about['name']}", key="about-link", help="Open the offer page" if trend else "Open the product page"):
        st.query_params.from_dict(
            {"view": "trend", "t": about["id"], "from": "chat", "c": conversation_id}
            if trend
            else {"view": "product", "p": about["id"], "from": "chat", "c": conversation_id}
        )
        st.rerun()


def main() -> None:
    st.set_page_config(page_title="ShopperBuddy", page_icon="🛒", layout="centered")
    css = "".join(
        (Path(__file__).parent / name).read_text(encoding="utf-8") for name in ("theme.css", "header.css", "onboarding/onboarding.css")
    )
    st.markdown(f"<style>{css}{mascot.page_css()}</style>", unsafe_allow_html=True)

    params = st.query_params
    requested = params.get("c", "")
    client = ApiClient(api_url_from_env())
    # Nothing cached yet: Buddy and one line instead of a half-filled page while the first data loads.
    loading = st.empty()
    cold = data_cache.is_cold(client.base_url)
    if cold:
        loading.markdown(loading_html(), unsafe_allow_html=True)
    try:
        model_kind = client.health()
        profile = client.get_profile()
        valid = bool(CONVERSATION_ID.fullmatch(requested))
        history, waiting, about = client.conversation(requested) if valid else ([], None, None)
        if cold:
            chat_list(client)
            data_cache.get(client.base_url, data_cache.OFFERS, client.trends)  # optional: None on failure
            with suppress(httpx.HTTPError):  # optional: Home just shows no chips
                data_cache.get(client.base_url, data_cache.SUGGESTIONS, client.suggestions)
    except httpx.HTTPError:
        loading.empty()
        st.error(API_DOWN)
        st.markdown(
            f'<div class="sb-home">{mascot.render(MascotState.OOPS, 120)}</div>',
            unsafe_allow_html=True,
        )
        st.stop()

    loading.empty()
    view = route(params, bool(history), bool(profile["onboarding_seen"]))
    st.html(scroll_script(view_key(view, params), to_end=view == "chat"), unsafe_allow_javascript=True)
    if view == "onboarding":
        render_onboarding(client, [b["name"] for b in profile["available_benefits"]])
        st.stop()
    if view in ("history", "offers", "settings"):
        with st.bottom:
            save_slot = st.container()  # the Settings tab's Save sits here, above the tab bar
            render_tab_bar(view)
        if view == "settings":
            render_settings_tab(client, model_kind, save_slot)
        else:
            (render_history if view == "history" else render_offers)(client)
        st.stop()
    if view == "product":
        render_product(client, params)
        st.stop()
    if view == "trend":
        render_trend(client, params)
        st.stop()
    # Streamlit's chat input cannot hold other controls, so the profiling level sits in the bottom bar above it.
    # The chips live in the bottom block too, so the page content always ends above them.
    with st.bottom:
        chips = st.empty()
        if view == "home":
            with chips.container():
                render_chips(client)
        render_control(client)
        typed = st.chat_input("Ask anything", max_chars=MAX_TEXT)
        render_tab_bar(view)
    home = st.empty()
    if view == "home" and not typed:
        history = []
        for stale in ("c", "view", "from"):  # Home carries no conversation
            params.pop(stale, None)
        with home.container():
            render_home(client, profile.get("display_name"))
    # A question choice sets this, then reruns: the label goes out as the shopper's next message.
    answer = st.session_state.pop(ANSWER_KEY, None)
    pending = typed or st.session_state.pop(PENDING_KEY, None) or (answer[1] if answer else None)
    if typed:
        answer = None  # typing instead of tapping closes the question (the API does that)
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
        chips.empty()

    groups = merge_history(history)
    # Each reply's avatar shows the state it ended in; the header follows the newest one.
    last = len(groups) - 1
    ended = [ended_state(g, newest=i == last and not pending) for i, g in enumerate(groups)]
    header_state = ended[-1] if ended and not pending else MascotState.IDLE
    # The page runtime installs once and keeps the live copies in step (mascot module).
    # Opening the app greets once (home or a reopened conversation), then rests.
    st.html(mascot.runtime_html(header_state), unsafe_allow_javascript=True)
    asked = st.session_state.get(ASKED_KEY) or {}
    if about is None and asked.get("c") == conversation_id:
        about = {"kind": asked.get("kind", "product"), "id": asked["id"], "name": asked["name"]}  # not stored yet
    if view == "chat":
        render_header(client, model_kind, header_state)
        if about is not None:
            render_about(about, conversation_id)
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
            if group["advice"]:
                st.caption(ADVICE_NOTE)
            # Only the newest, still unanswered question shows its choices.
            open_question = index == len(groups) - 1 and not pending
            for card_index, card in enumerate(group["cards"]):
                choice = render_card(card, f"m{index}-c{card_index}", open_question)
                clicked = clicked or choice
    # A product picked from a list: Buddy asks once, Yes sends the deal search in this chat, Keep looking sends nothing.
    if (chosen := pick.picked(conversation_id)) is not None and not pending:
        with st.chat_message("assistant", avatar=mascot.data_uri(MascotState.IDLE)):
            answer_to_pick = pick.render_confirm(chosen)
        if answer_to_pick is not None:
            pick.drop(conversation_id)
            if answer_to_pick == "yes":
                st.session_state[PENDING_KEY] = pick.deal_request(chosen)
            st.rerun()
    if not pending:
        render_more(conversation_id)
        render_setting_events(client, conversation_id)
    if waiting and waiting.get("kind") == "memory" and not pending:
        with st.chat_message("assistant", avatar=mascot.data_uri(MascotState.IDLE)):
            choice = render_card(waiting, QUESTION_KEY, True)
        if choice:
            st.session_state[ANSWER_KEY] = (choice["id"], choice["label"])
            st.rerun()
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
            first = asked.get("c") == conversation_id and not history  # `about` rides on the first message
            sent_about = {"kind": asked.get("kind", "product"), "id": asked["id"]} if first else None
            source = (
                client.answer(conversation_id, answer[0], progress=True)
                if answer
                else client.send(conversation_id, pending, sent_about, progress=True)
            )
            events = watch(source, feed, tell)
            # The progress line, then the reply text, then the cards' slot: ready rows now, full cards after.
            line = st.empty()
            text = st.container()
            slot = st.empty()
            progress = progress_view.ProgressView(line, slot, conversation_id)
            with text:
                st.write_stream(reply_tokens(events, cards, progress))
                if progress.advice:
                    st.caption(ADVICE_NOTE)
            progress.finish()
            more = st.session_state.setdefault(progress_view.MORE_KEY, {})
            more.pop(conversation_id, None)
            if progress.budget_hit:
                more[conversation_id] = True
            # The chat list changed; a deal found may change what Worth a look shows.
            shown_deal = any(card.get("type") == "deal" for card in cards)
            data_cache.drop(client.base_url, data_cache.RECENT, *([data_cache.OFFERS] if shown_deal else []))
            # Same key scheme as the history render, so a click survives the rerun.
            with slot.container():
                for card_index, card in enumerate(cards):
                    memory = card.get("kind") == "memory"
                    render_card(card, QUESTION_KEY if memory else f"m{len(groups) + 1}-c{card_index}", True)
                render_more(conversation_id)
                render_setting_events(client, conversation_id)


main()
