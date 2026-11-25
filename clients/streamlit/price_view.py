"""One drawing of a price, wherever a deal price shows: `~~€299.00~~ → €238.99  −€60.01`.

The struck price is drawn only when the card data carries a real reference (the next shop's total,
or a source's own reference price); there is no other way to get one. Every amount comes from the
API already formatted; this module never adds, rounds or compares money (ADR 0001, ADR 0002).
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from html import escape
from typing import Any

from cards_view import md_escape, money

NO_SAVING = {"", "0", "0.00"}


@dataclass(frozen=True)
class Price:
    amount: str
    currency: str
    reference: str | None = None  # the price it is struck against; None draws the amount alone
    saving: str | None = None  # reference minus amount, as the API sent it; "0.00" draws no chip


def deal_price(card: dict[str, Any]) -> Price:
    """A deal card's price: struck against the next shop's total when the API reports a saving."""
    others = card.get("others") or []
    saving = str(card.get("saving") or "")
    if others and saving not in NO_SAVING:
        return Price(card["best"]["total_cost"], card["currency"], others[0]["total_cost"], saving)
    return Price(card["best"]["total_cost"], card["currency"])


def trend_price(card: dict[str, Any]) -> Price:
    """A Worth a look card's price: struck only when the source gave a reference price."""
    return Price(card["amount"], card["currency"], card.get("reference_amount"), card.get("saving_amount"))


def price_html(price: Price, chip: bool = True) -> str:
    """The price row; `chip=False` leaves out the saving chip where it does not fit (a tile)."""
    now = f'<span class="sb-price__now">{escape(money(price.amount, price.currency))}</span>'
    was = ""
    if price.reference:
        was = (
            f'<s class="sb-price__was">{escape(money(price.reference, price.currency))}</s>'
            '<span class="sb-price__arrow" aria-hidden="true">→</span>'
        )
    save = ""
    if chip and price.reference and (price.saving or "") not in NO_SAVING:
        save = f'<span class="sb-price__save">−{escape(money(str(price.saving), price.currency))}</span>'
    return f'<span class="sb-price">{was}{now}{save}</span>'


def price_md(price: Price) -> str:
    """The same price inside a Markdown label (a History row button): struck, arrow, bold green."""
    now = f"**:green[{md_escape(money(price.amount, price.currency))}]**"
    if not price.reference:
        return now
    return f":gray[~~{md_escape(money(price.reference, price.currency))}~~] → {now}"


def posted_ago(now: datetime, then: datetime) -> str:
    """When a deal was posted, in words: "just now", "3 h ago", "yesterday", "2 days ago"."""
    if then.tzinfo is None:  # a feed time without a zone is read as UTC, never as the server's clock
        then = then.replace(tzinfo=UTC)
    seconds = int((now - then).total_seconds())
    if seconds < 3600:
        return "just now" if seconds < 60 else f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    days = seconds // 86400
    return "yesterday" if days == 1 else f"{days} days ago"
