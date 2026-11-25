"""Home's "Worth a look today" section (UX 13).

Catalog and feed text is untrusted: the card drawing escapes every string. The client keeps no
copy of cards between reruns.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import data_cache
import streamlit as st
from api_client import ApiClient
from cards_view import _safe_url, ago, md_escape, tile_tap
from product_card import from_trend_card, product_card_html

MAX_CARDS = 6


def section_marks(body: dict[str, Any], now: datetime) -> list[str]:
    """The marks on the title: "Sample data" for sample cards, "Updated <ago>" only when stale."""
    marks = []
    if body.get("source") == "sample":
        marks.append("Sample data")
    if body.get("stale") is True:
        marks.append(f"Updated {ago(now, datetime.fromisoformat(body['built_at']))}")
    return marks


def open_trend(card: dict[str, Any]) -> None:
    """A catalog card opens the product page; an outside offer opens the trend page."""
    target = card["target"]
    if target["kind"] == "trend":
        st.query_params.from_dict({"view": "trend", "t": target["id"], "from": "offers"})
    else:
        st.query_params.from_dict({"view": "product", "p": target["id"], "from": "offers"})
    st.rerun()


def render_trends(client: ApiClient, now: datetime | None = None) -> None:
    """Up to six cards in two columns; nothing at all when the call fails or there are none."""
    body = data_cache.get(client.base_url, data_cache.OFFERS, client.trends)
    cards = (body or {}).get("cards") or []
    if body is None or not cards:
        return
    marks = "".join(f'<span class="sb-mark sb-mark--soft">{m}</span>' for m in section_marks(body, now or datetime.now(UTC)))
    st.markdown(f'<div class="sb-section sb-section--trends">Worth a look today{marks}</div>', unsafe_allow_html=True)
    cards = cards[:MAX_CARDS]
    for start in range(0, len(cards), 2):
        for column, card in zip(st.columns(2), cards[start : start + 2]):
            column.markdown(product_card_html(from_trend_card(card)), unsafe_allow_html=True)
            target = card.get("target") or {}
            if target.get("kind") in ("product", "trend") and target.get("id"):
                if tile_tap(column, card["title"], f"trend-{card['id']}"):
                    open_trend(card)
            elif _safe_url(link := str(card.get("link") or (card.get("source") or {}).get("url") or "")):
                column.link_button(f"Open at {md_escape(card['shop'])}", link, width="stretch")
