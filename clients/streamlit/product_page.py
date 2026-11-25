"""The product page: one catalog product, today's total and how it is made (UX 10).

Catalog text is untrusted: every string from the API goes through html.escape.
"""

from __future__ import annotations

from decimal import Decimal
from html import escape
from typing import Any

import httpx
import streamlit as st
from api_client import API_DOWN, CONVERSATION_ID, MAX_TEXT, ApiClient
from cards_view import _safe_url, day_month, money, weekday
from dialogs import breakdown_html
from price_view import deal_price, price_html
import mascot
from mascot import MascotState
from uuid import uuid4
from views import ASKED_KEY, PENDING_KEY


def go_back(params: Any) -> None:
    """Back to where the shopper came from: the chat (keeping `c`), History, Worth a look, else Home."""
    came, conversation = params.get("from", ""), params.get("c", "")
    target: dict[str, str] = {}
    if came == "chat" and CONVERSATION_ID.fullmatch(conversation):
        target = {"view": "chat", "c": conversation}
    elif came == "offers":
        target = {"view": "offers"}
    elif came == "history":
        target = {"view": "history"}
        if CONVERSATION_ID.fullmatch(conversation):
            target["from"] = conversation
    st.query_params.from_dict(target)
    st.rerun()


def render_back(params: Any, title: str) -> None:
    with st.container(key="sb-header-row", horizontal=True, vertical_alignment="center"):
        if st.button("←", key="nav-back", help="Back", width="content"):
            go_back(params)
        st.markdown(f'<div class="sb-header sb-header--page">{escape(title)}</div>', unsafe_allow_html=True, width="stretch")


def offers_html(offers: list[dict[str, Any]], currency: str) -> str:
    """One row per shop in the order given (cheapest total first); the best row is marked."""
    rows = []
    for o in offers:
        free = Decimal(o["shipping"]) == 0
        delivery = "free delivery" if free else f"delivery {money(o['shipping'], currency)}"
        best = '<span class="sb-mark sb-mark--best">Best</span>' if o["is_best"] else ""
        detail = (
            f"{money(o['price'], currency)} · {delivery} · arrives {weekday(o['arrives_on'])}"
            f" · price from {day_month(o['found_on'])}"
        )
        rows.append(
            f'<div class="sb-offer{" sb-offer--best" if o["is_best"] else ""}">'
            f'<div class="sb-offer__main"><span class="sb-offer__shop">{escape(o["shop"])}{best}</span>'
            f'<span class="sb-offer__total">{escape(money(o["total_cost"], currency))}</span></div>'
            f'<div class="sb-meta">{escape(detail)}</div></div>'
        )
    return f'<div class="sb-offers">{"".join(rows)}</div>' if rows else ""


def benefit_mark(benefit: dict[str, Any]) -> str:
    """The one mark on a discount row (plain text)."""
    if benefit["applied"]:
        return "applied"
    if benefit["held"] is True:
        return "you hold this"
    if benefit["held"] is False:
        return "not yours yet"
    shop = benefit.get("shop")
    return f"open to anyone at {shop}" if shop else "open to anyone"


def benefit_html(benefit: dict[str, Any]) -> str:
    mark = benefit_mark(benefit)
    tone = "ok" if mark == "applied" else "soft"
    return (
        '<div class="sb-benefit">'
        f'<span class="sb-benefit__name">{escape(benefit["name"])}</span>'
        f'<span class="sb-mark sb-mark--{tone}">{escape(mark)}</span></div>'
    )


def head_html(product: dict[str, Any]) -> str:
    return (
        '<div class="sb-pp-head">'
        f'<div class="sb-thumb sb-thumb--{int(product["tint"])}">{escape(product["icon"])}</div>'
        f'<div><div class="sb-pp-name">{escape(product["name"])}</div>'
        f'<div class="sb-meta">{escape(product["category"].capitalize())}</div></div></div>'
    )


def total_html(deal: dict[str, Any]) -> str:
    best = deal["best"]
    sample = " · sample data" if deal.get("sample") else ""
    return (
        '<div class="sb-card"><div class="sb-card__label">Total cost</div>'
        f'<div class="sb-total">{price_html(deal_price(deal))}</div>'
        f'<div class="sb-meta">{escape(best["shop"])} · arrives {weekday(best["arrives_on"])}'
        f" · price from {day_month(best['found_on'])}{sample}</div></div>"
    )


def section(title: str) -> None:
    st.markdown(f'<div class="sb-section">{escape(title)}</div>', unsafe_allow_html=True)


def start_conversation(product: dict[str, Any], text: str | None, kind: str = "product") -> None:
    """Open a new conversation about this item; the chat view sends `text` (if any) with `about`."""
    conversation = uuid4().hex
    if text is not None:
        st.session_state[PENDING_KEY] = text
    st.session_state[ASKED_KEY] = {"c": conversation, "kind": kind, "id": product["id"], "name": product["name"]}
    st.query_params.from_dict({"view": "chat", "c": conversation})
    st.rerun()


def ask_buddy_css() -> str:
    """The icon of the Ask Buddy button: Idle at rest, Listening on hover or keyboard focus."""
    idle, listening = mascot.data_uri(MascotState.IDLE), mascot.data_uri(MascotState.LISTENING)
    return (
        "<style>"
        f'.st-key-ask-buddy button {{ background-image: url("{idle}"); }}'
        f'.st-key-ask-buddy button:hover, .st-key-ask-buddy button:focus-visible {{ background-image: url("{listening}"); }}'
        "</style>"
    )


def render_ask_buddy(product: dict[str, Any]) -> None:
    """Open an empty chat about this product; the ask bar there takes the first question."""
    with st.container(key="ask-buddy-box", gap=None):
        st.markdown(ask_buddy_css(), unsafe_allow_html=True)
        if st.button("Ask Buddy", key="ask-buddy", width="stretch"):
            start_conversation(product, None)


def render_ask(product: dict[str, Any], prompts: list[dict[str, str]]) -> None:
    """Suggested questions as buttons, then the pinned ask bar. Neither sends a product fact."""
    if prompts:
        section("Ask about this product")
    for prompt in prompts:
        if st.button(prompt["label"], key=f"prompt-{prompt['id']}", width="stretch"):
            start_conversation(product, prompt["text"])
    with st.bottom:
        typed = st.chat_input(f"Ask about {product['name']}", max_chars=MAX_TEXT)
    if typed:
        start_conversation(product, typed)


def render_product(client: ApiClient, params: Any) -> None:
    """The page for `params["p"]`; an unknown product says so and keeps Back."""
    try:
        detail = client.product(params["p"])
    except httpx.HTTPError:
        render_back(params, "Product")
        st.error(API_DOWN)
        return
    if detail is None:
        render_back(params, "Product")
        st.markdown('<div class="sb-empty">Not in the catalog</div>', unsafe_allow_html=True)
        return
    product, deal = detail["product"], detail["deal"]
    render_back(params, "Product")
    st.markdown(head_html(product), unsafe_allow_html=True)
    st.markdown(total_html(deal), unsafe_allow_html=True)
    best = deal["best"]
    if _safe_url(best["url"]):
        st.link_button(f"Go to {best['shop']}", best["url"], width="stretch")
    render_ask_buddy(product)
    section("How the total is made")
    st.markdown(breakdown_html(deal["breakdown"], deal["currency"], best["total_cost"]), unsafe_allow_html=True)
    section("All shops")
    st.markdown(offers_html(detail["offers"], deal["currency"]), unsafe_allow_html=True)
    if detail["benefits"]:
        section("Discounts and deals")
    for benefit in detail["benefits"]:
        st.markdown(benefit_html(benefit), unsafe_allow_html=True)
        if not benefit["applied"] and benefit["held"] is False:
            if st.button("Add in Settings", key=f"benefit-add-{benefit['id']}"):
                st.query_params.from_dict({"view": "settings"})
                st.rerun()
    render_ask(product, detail["prompts"])
