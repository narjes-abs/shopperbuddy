"""The trend page: one outside offer, only what its source gave in structured fields (UX 21).

Source text is untrusted: every string goes through html.escape and a link must be http(s).
"""

from __future__ import annotations

from datetime import datetime
from html import escape
from typing import Any

import httpx
import streamlit as st
from api_client import API_DOWN, MAX_TEXT, ApiClient, TrendEnded
from cards_view import _safe_url, day_month, money, weekday
from cards_view import md_escape
from price_view import price_html, trend_price
from product_card import _SAVING_TEXT, AMOUNT_LABELS
from product_page import render_back, start_conversation

PAGE_LABELS = {"total_cost": "total cost", "offer_price": AMOUNT_LABELS["offer_price"]}


def found_text(card: dict[str, Any]) -> str:
    """"found 21 Nov, 09:30" when the source was read at a known time, else the date alone."""
    fetched = (card.get("source") or {}).get("fetched_at")
    if fetched:
        return f"found {day_month(fetched[:10])}, {datetime.fromisoformat(fetched):%H:%M}"
    return f"found {day_month(card['found_on'])}"


def saving_line(card: dict[str, Any]) -> str | None:
    for reason in card.get("reasons") or []:
        if reason.get("kind") == "saving" and reason.get("against") in _SAVING_TEXT:
            return _SAVING_TEXT[reason["against"]].format(amount=money(reason["amount"], card["currency"]))
    return None


def facts_html(card: dict[str, Any], compact: bool = False) -> str:
    """Title, the amount with its label, the shop and dates, and the saving; nothing computed."""
    meta = [escape(card["shop"]), escape(found_text(card))]
    if card.get("ends_on"):
        meta.append(f"ends {weekday(card['ends_on'])} {day_month(card['ends_on'])}")
    saving = saving_line(card)
    saving_html = f'<div class="sb-pc-chips"><span class="sb-chip">{escape(saving)}</span></div>' if saving else ""
    icon = escape(str((card.get("picture") or {}).get("icon", "")))
    tint = int((card.get("picture") or {}).get("tint", 0))
    title = escape(card["title"])
    head = (  # in a chat bubble the title is one line inside the card, without the tile
        f'<div class="sb-pp-name">{title}</div>'
        if compact
        else '<div class="sb-pp-head">'
        f'<div class="sb-thumb sb-thumb--{tint}">{icon}</div><div><div class="sb-pp-name">{title}</div></div></div>'
    )
    return (
        f'{"" if compact else head}<div class="sb-card">{head if compact else ""}'
        f'<div class="sb-card__label">{escape(PAGE_LABELS.get(card["amount_label"], ""))}</div>'
        f'<div class="sb-total">{price_html(trend_price(card), chip=False)}</div>'
        f'<div class="sb-meta">{" · ".join(meta)}</div>{saving_html}</div>'
    )


def render_trend(client: ApiClient, params: Any) -> None:
    """The page for `params["t"]`: ended offers say so, unknown ones go Home (navigation rule 5)."""
    try:
        card = client.trend(params["t"])
    except TrendEnded:
        render_back(params, "Offer")
        st.markdown('<div class="sb-empty">This offer has ended.</div>', unsafe_allow_html=True)
        return
    except httpx.HTTPError:
        render_back(params, "Offer")
        st.error(API_DOWN)
        return
    if card is None:
        st.query_params.from_dict({})
        st.rerun()
        return
    render_back(params, "Offer")
    st.markdown(facts_html(card), unsafe_allow_html=True)
    source = card.get("source") or {}
    if _safe_url(str(source.get("url") or "")):
        st.link_button(f"See it at {md_escape(str(card['shop']))}", source["url"], width="stretch")
        st.link_button(f"Spotted on {md_escape(str(source['name']))}", source["url"], width="stretch")
    with st.bottom:
        typed = st.chat_input("Ask about this offer", max_chars=MAX_TEXT)
    if typed:
        start_conversation({"id": card["id"], "name": card["title"]}, typed, "trend")
