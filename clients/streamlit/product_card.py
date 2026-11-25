"""The product card: one drawing of a product with one amount, wherever it shows (seam 4, pure).

Catalog text is untrusted: every string goes through `html.escape`. The card has no field for
stars, review counts, percents or countdowns, so it cannot draw them. A price is struck only
against a reference the card data carries (`price_view`).
"""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import Any

from datetime import UTC, datetime

from cards_view import day_month, money, weekday
from price_view import Price, posted_ago, price_html

MAX_CHIPS = 2
AMOUNT_LABELS = {
    "total_cost": "total incl. delivery",
    "offer_price": "price, delivery not included",
}


@dataclass(frozen=True)
class ProductCardView:
    """What the card needs (spec, Data Shapes "Product card"). `amount` is already formatted."""

    picture: dict[str, Any]  # {icon, tint} or {image}; an image is drawn as the tile until UX 23
    badge: str | None
    title: str
    chips: list[str]
    warn_chips: list[str]
    note: str | None
    amount: str
    amount_label: str  # "total_cost" or "offer_price"
    currency: str
    shop: str
    found_on: str | None  # ISO date
    sample: bool
    reference: str | None = None  # a reference price from the data; None draws no struck price
    saving: str | None = None
    posted_at: str | None = None  # ISO time a deal site posted it; shown as "2 days ago"


def _chips(view: ProductCardView) -> str:
    """Warning chips first, then the others, at most MAX_CHIPS in all."""
    drawn = [(c, " sb-chip--warn") for c in view.warn_chips] + [(c, "") for c in view.chips]
    return "".join(
        f'<span class="sb-chip{extra}">{escape(text)}</span>' for text, extra in drawn[:MAX_CHIPS]
    )


def _meta(view: ProductCardView, now: datetime | None) -> str:
    """Shop, then when: the posting time when the source gave one, else the price date."""
    parts = [escape(view.shop)]
    if view.posted_at:
        parts.append(posted_ago(now or datetime.now(UTC), datetime.fromisoformat(view.posted_at)))
    elif view.found_on:
        parts.append(f"price from {day_month(view.found_on)}")
    if view.sample:
        parts.append("sample data")
    return " · ".join(parts)


def product_card_html(view: ProductCardView, now: datetime | None = None, row: bool = False) -> str:
    """A tile (two across, Worth a look) or, with `row`, a full-width row: picture left, full title (chat compare)."""
    badge = f'<span class="sb-best">{escape(view.badge)}</span>' if view.badge else ""
    icon = escape(str(view.picture.get("icon", "")))
    tint = int(view.picture.get("tint", 0))
    note = f'<div class="sb-note">{escape(view.note)}</div>' if view.note else ""
    label = AMOUNT_LABELS.get(view.amount_label, "")
    price = Price(view.amount, view.currency, view.reference, view.saving)
    return (
        f'<div class="sb-tile{" sb-tile--row" if row else ""}{" sb-tile--best" if view.badge else ""}">'
        f"{badge}"
        f'<div class="sb-thumb sb-thumb--{tint}">{icon}</div>'
        f'<div class="sb-pc-title">{escape(view.title)}</div>'
        f'<div class="sb-pc-chips">{_chips(view)}</div>'
        f"{note}"
        f'<div class="sb-pc-amount"><span class="sb-total">{price_html(price, chip=False)}</span>'
        f'<span class="sb-pc-label">{escape(label)}</span></div>'
        f'<div class="sb-meta">{_meta(view, now)}</div>'
        "</div>"
    )


def from_compare_item(item: dict[str, Any], currency: str) -> ProductCardView:
    """One compare item as a card; the reason is the note unless the Over budget chip says it."""
    over = bool(item["over_budget"])
    product = item["product"]
    return ProductCardView(
        picture={"icon": product["icon"], "tint": product["tint"]},
        badge="Best fit" if item["best_fit"] else None,
        title=product["name"],
        chips=[c for c in item["chips"] if c != "Over budget"],
        warn_chips=["Over budget"] if over else [],
        note=None if over else item["reason"],
        amount=item["total_cost"],
        amount_label="total_cost",
        currency=currency,
        shop=item["shop"],
        found_on=item["deal"]["best"]["found_on"],
        sample=bool(item["deal"].get("sample", False)),
    )


_SAVING_TEXT = {
    "next_shop": "{amount} less than the next shop",
    "list_price": "{amount} under the shop's list price",
    "lowest_seen": "{amount} below the lowest price seen",
}


def _chip_of(reason: dict[str, str], currency: str) -> str | None:
    kind = reason.get("kind")
    if kind == "saving" and reason.get("against") in _SAVING_TEXT:
        return _SAVING_TEXT[reason["against"]].format(amount=money(reason["amount"], currency))
    if kind == "deal":
        return reason["name"]
    if kind == "your_benefit":
        return f"With your {reason['name'].lower()}"
    if kind == "ends":
        return f"Ends {weekday(reason['date'])} {day_month(reason['date'])}"
    return None  # an unknown kind draws nothing


def reasons_to_chips(reasons: list[dict[str, str]], currency: str) -> list[str]:
    """The chips that say in money why a trend card is there: in order, at most MAX_CHIPS."""
    chips = (_chip_of(r, currency) for r in reasons)
    return [c for c in chips if c is not None][:MAX_CHIPS]


def from_trend_card(card: dict[str, Any]) -> ProductCardView:
    """A trend card (`GET /trends`) as a product card. Only the shared fields are read, so a card
    of a kind this client does not know is drawn the same way."""
    return ProductCardView(
        picture=card["picture"],
        badge=None,
        title=card["title"],
        chips=reasons_to_chips(card["reasons"], card["currency"]),
        warn_chips=[],
        note=None,
        amount=card["amount"],
        amount_label=card["amount_label"],
        currency=card["currency"],
        shop=card["shop"],
        found_on=card.get("found_on"),
        sample=bool(card.get("sample")),
        reference=card.get("reference_amount"),
        saving=card.get("saving_amount"),
        posted_at=card.get("posted_at"),
    )
