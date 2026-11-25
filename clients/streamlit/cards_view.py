"""Draw the API's cards (deal, question, compare). Catalog text is untrusted: escape it (spec)."""

from __future__ import annotations

import re
from datetime import UTC, date, datetime
from html import escape
from typing import Any

import streamlit as st
from streamlit.delta_generator import DeltaGenerator

def md_escape(text: str) -> str:
    """A button label is Markdown: show the shopper's own characters as typed ($, *, _, :, ...)."""
    return re.sub(r"([\\`*_\[\]$<>~|:#])", r"\\\1", text)


def tile_tap(column: DeltaGenerator, title: str, key: str) -> bool:
    """The tap target of the tile drawn just above it in `column`; header.css lays it invisibly over the whole tile."""
    return column.button(f"Open {md_escape(title)}", key=f"tile-{key}", width="stretch")


SYMBOLS = {"EUR": "€", "USD": "$", "GBP": "£"}


def money(amount: str, currency: str) -> str:
    """Put the currency symbol before an amount the API already formatted (`pricing.format_money`).

    The client never rounds or adds money: it does not import the backend package (ADR 0001).
    """
    return f"{SYMBOLS.get(currency, currency + ' ')}{amount}"


def weekday(iso_date: str) -> str:
    return f"{date.fromisoformat(iso_date):%a}"


def day_month(iso_date: str) -> str:
    d = date.fromisoformat(iso_date)
    return f"{d.day} {d:%b}"


def ago(now: datetime, then: datetime) -> str:
    """How long ago, in the largest whole unit; under a minute (or in the future) is "just now"."""
    seconds = int((now - then).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def chips_html(chips: list[str], warn: list[str] | None = None) -> str:
    out = [f'<span class="sb-chip">{escape(c)}</span>' for c in chips]
    out += [f'<span class="sb-chip sb-chip--warn">{escape(c)}</span>' for c in warn or []]
    return "".join(out)


def deal_card_html(card: dict[str, Any], now: datetime | None = None) -> str:
    """The deal card. `now` is only for a cached deal's "Found ... ago" line (default: the clock)."""
    from price_view import deal_price, price_html  # price_view imports this module

    best = card["best"]
    warn = ["Stacking not confirmed"] if card["unconfirmed_stacking"] else []
    sample = " · sample data" if card.get("sample") else ""
    found = ""
    if card.get("cached") and card.get("cached_at"):
        then = datetime.fromisoformat(card["cached_at"])
        found = f'<div class="sb-meta">Found {ago(now or datetime.now(UTC), then)}</div>'
    warning = f'<div class="sb-warning">{escape(card["warning"])}</div>' if card.get("warning") else ""
    return (
        '<div class="sb-card">'
        f'<div class="sb-card__label">Total cost · {escape(card["product"]["name"])}</div>'
        f'<div class="sb-total">{price_html(deal_price(card))}</div>'
        f'<div class="sb-meta">{escape(best["shop"])} · arrives {weekday(best["arrives_on"])}'
        f" · price from {day_month(best['found_on'])}{sample}</div>"
        f"{found}"
        f"<div>{chips_html(card['chips'], warn)}</div>"
        f"{warning}"
        "</div>"
    )


def next_best_html(card: dict[str, Any]) -> str:
    runner = card["runner_up"]
    if not runner:
        return ""
    from price_view import Price, price_html  # price_view imports this module

    total = price_html(Price(runner["total_cost"], card["currency"]))
    return (
        f'<div class="sb-next">Next best: {escape(runner["shop"])} {total}, '
        f"arrives {weekday(runner['arrives_on'])}.</div>"
    )


def compare_tile_html(item: dict[str, Any], currency: str) -> str:
    from product_card import from_compare_item, product_card_html  # product_card imports this module

    return product_card_html(from_compare_item(item, currency), row=True)


def _safe_url(url: str) -> bool:
    return url.startswith(("https://", "http://"))


def open_product(product_id: str) -> None:
    """Go to the product page, remembering the conversation to come back to."""
    params = {"view": "product", "p": product_id, "from": "chat"}
    if conversation := st.query_params.get("c"):
        params["c"] = conversation
    st.query_params.from_dict(params)
    st.rerun()


def render_deal(card: dict[str, Any], key: str) -> None:
    st.markdown(deal_card_html(card), unsafe_allow_html=True)
    best = card["best"]
    if _safe_url(best["url"]):
        st.link_button(f"Go to {best['shop']}", best["url"], width="stretch")
    if st.button("How is this calculated? ›", key=f"{key}-how"):
        open_product(card["product"]["id"])
    st.markdown(next_best_html(card), unsafe_allow_html=True)


def render_compare(card: dict[str, Any], key: str, active: bool = False) -> None:
    """One full-width card per choice, so a phone shows whole titles and reasons; a tap opens the product
    page. On the newest list each card holds "This one", which hands the product to a deal search (pick.py)."""
    import pick  # late: keeps this module free of page state

    for index, item in enumerate(card["items"]):
        box = st.container(key=f"cmp-{key}-{index}")
        box.markdown(compare_tile_html(item, card["currency"]), unsafe_allow_html=True)
        if tile_tap(box, item["product"]["name"], f"{key}-{index}"):
            open_product(item["product"]["id"])
        if active and box.button("This one", key=f"pick-{key}-{index}", width="stretch"):
            pick.pick(st.query_params.get("c", ""), item["product"])
            st.rerun()


def render_question(card: dict[str, Any], key: str, active: bool) -> dict[str, Any] | None:
    """The question text, then (only while it is the open question) one button per choice.

    Returns the clicked choice, if any. `key` must be unique on the page.
    """
    st.markdown(escape(card["text"]))
    if card.get("assumed"):  # a memory question says what it assumed (MVP 09)
        st.markdown(f'<div class="sb-meta">I assumed: {escape(str(card["assumed"]))}</div>', unsafe_allow_html=True)
    if not active:
        return None
    for index, choice in enumerate(card["choices"]):
        if st.button(choice["label"], key=f"{key}-choice-{index}"):
            clicked: dict[str, Any] = choice
            return clicked
    return None


def render_card(card: dict[str, Any], key: str, active: bool = False) -> dict[str, Any] | None:
    """Draw one card; returns the chosen question choice, else None."""
    if card["type"] == "deal":
        render_deal(card, key)
    elif card["type"] == "compare":
        render_compare(card, key, active)
    elif card["type"] == "offer":
        from trend_page import facts_html  # late: trend_page imports this module

        st.markdown(facts_html(card, compact=True), unsafe_allow_html=True)
    elif card["type"] == "question":
        return render_question(card, key, active)
    return None
