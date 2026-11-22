"""Details and Settings dialogs. Bodies are plain functions; `st.dialog` only wraps them.

Catalog text is untrusted: everything put into HTML goes through html.escape.
"""

from __future__ import annotations

from html import escape
from typing import Any

import httpx
import streamlit as st
from api_client import API_DOWN, ApiClient
from cards_view import day_month, money, weekday

LEVEL_KEY = "settings-level"


def signed_money(amount: str, currency: str) -> str:
    """"-20.00" -> "-€20.00"; the sign goes before the symbol."""
    if amount.startswith("-"):
        return "-" + money(amount[1:], currency)
    return money(amount, currency)


def breakdown_html(lines: list[dict[str, Any]], currency: str, total: str) -> str:
    rows = "".join(
        f"<tr><td>{escape(line['description'])}</td>"
        f"<td>{escape(signed_money(line['amount'], currency))}</td></tr>"
        for line in lines
    )
    rows += f"<tr><td>Total cost</td><td>{escape(signed_money(total, currency))}</td></tr>"
    return f'<table class="sb-breakdown">{rows}</table>'


def details_html(card: dict[str, Any], reason: str | None) -> str:
    best = card["best"]
    currency = card["currency"]
    parts = [
        f'<div class="sb-card__label">{escape(card["product"]["name"])}</div>',
        f'<div class="sb-total">{escape(money(best["total_cost"], currency))}</div>',
        f'<div class="sb-meta">{escape(best["shop"])} · arrives {weekday(best["arrives_on"])}</div>',
        breakdown_html(card["breakdown"], currency, best["total_cost"]),
    ]
    if reason:
        parts.append(f"<div><b>Why it fits</b></div><div>{escape(reason)}</div>")
    others = [
        f"<div>{escape(o['shop'])} {escape(money(o['total_cost'], currency))}, "
        f"arrives {weekday(o['arrives_on'])}</div>"
        for o in card["others"]
    ]
    if others:
        parts.append("<div><b>Other shops</b></div>" + "".join(others))
    parts.append(
        f'<div class="sb-next">Prices from the sample catalog, found {day_month(best["found_on"])}</div>'
    )
    return "".join(parts)


def render_details(card_or_item: dict[str, Any]) -> None:
    """A deal card, or a compare item (which carries its deal and a reason)."""
    card = card_or_item.get("deal", card_or_item)
    reason = card_or_item.get("reason") if "deal" in card_or_item else None
    st.markdown(details_html(card, reason), unsafe_allow_html=True)
    url = card["best"]["url"]
    if url.startswith(("https://", "http://")):
        st.link_button(f"Go to {card['best']['shop']}", url, width="stretch")


@st.dialog("Details")
def details_dialog(card_or_item: dict[str, Any]) -> None:
    render_details(card_or_item)


def save_profile(client: ApiClient, **fields: Any) -> bool:
    """Save settings; on a dropped connection show the friendly error and return False."""
    try:
        client.put_profile(**fields)
    except httpx.HTTPError:
        st.error(API_DOWN)
        return False
    return True


def render_settings(client: ApiClient, model_kind: str = "") -> None:
    if model_kind == "demo":
        st.caption("Demo: scripted answers on sample data")
    profile = client.get_profile()
    benefits = {b["id"]: b for b in profile["available_benefits"]}
    held = [i for i in profile["held_benefit_ids"] if i in benefits]
    level = st.slider("Assumption level", 1, 5, profile["assumption_level"], key=LEVEL_KEY)
    st.caption("1 = Ask me more · 5 = Assume more")

    st.markdown("**Remembered discounts**")
    if not held:
        st.caption("None yet.")
    for benefit_id in held:
        name = benefits[benefit_id]["name"]
        if st.button(f"Forget {name}", key=f"settings-forget-{benefit_id}"):
            remaining = [i for i in held if i != benefit_id]
            if save_profile(
                client, held_benefit_ids=remaining, benefits_answered=bool(remaining)
            ):
                st.rerun()

    st.markdown("**Add a discount**")
    added = [
        benefit_id
        for benefit_id, benefit in benefits.items()
        if benefit_id not in held
        and st.checkbox(benefit["name"], key=f"settings-add-{benefit_id}")
    ]
    st.caption(f"Country · currency: {profile['country']} · {profile['currency']} (sample catalog)")
    if st.button("Save", key="settings-save", type="primary"):
        chosen = held + added
        # Holding a discount answers the quick question; saving none leaves the answer as it was.
        answered = {"benefits_answered": True} if chosen else {}
        if save_profile(client, assumption_level=level, held_benefit_ids=chosen, **answered):
            st.rerun()


@st.dialog("Settings")
def settings_dialog(client: ApiClient, model_kind: str = "") -> None:
    render_settings(client, model_kind)
