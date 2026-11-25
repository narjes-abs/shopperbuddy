"""What feed and page adapters share: text cleaning and the one place a Candidate is built.

Numbers arrive here already read from structured fields; the saving is the pricing module's.
"""
from __future__ import annotations

import hashlib
import html
import re
from datetime import date, datetime, timedelta
from decimal import Decimal

from shopperbuddy import pricing
from shopperbuddy.config import TrendSource
from shopperbuddy.trends import Candidate, Reference

MAX_TITLE = 80
MAX_SUMMARY = 160
LIFETIME = timedelta(hours=24)
BLOCKED_WORDS = ("adult", "erotic", "porn", "casino", "gambling", "betting", "lottery", "loan", "credit", "crypto", "forex")
LIVE_PICTURE = {"icon": "\U0001F3F7\uFE0F", "tint": 0, "image": None}  # a tag; the source's image only from UX 23
_TAGS = re.compile(r"<[^>]*>")


def clean(text: str | None, limit: int) -> str:
    """Tags removed, entities decoded, white space collapsed, cut to `limit` characters."""
    text = " ".join(_TAGS.sub(" ", html.unescape(text or "")).split())
    return text if len(text) <= limit else text[: limit - 1].rstrip() + "\u2026"


def offer_id(source_id: str, key: str) -> str:
    return f"live:{source_id}:{hashlib.sha1(key.encode()).hexdigest()[:10]}"  # noqa: S324 - an id, not security


def make_candidate(
    source: TrendSource, *, key: str, title: str, category: str, shop: str, link: str, now: datetime,
    today: date, price: Decimal, currency: str, reference: Decimal | None, delivery: Decimal | None,
    available: bool, end: datetime | None, code: str | None, summary: str | None, blocked: bool,
    trust: Decimal, featured: bool, posted_at: datetime | None = None, reference_kind: str = "list_price",
    hot: bool = False,
) -> Candidate:
    """A live offer candidate. With a known delivery cost the amount is a total cost (the reference
    gets the same delivery, so the saving is unchanged); otherwise it is the offer price."""
    label = "offer_price"
    if delivery is not None and price > 0:
        price = pricing.total_cost(price, delivery)
        reference = None if reference is None else pricing.total_cost(reference, delivery)
        label = "total_cost"
    card_id = offer_id(source.id, key)
    text = f"{title} {category}".casefold()
    return Candidate(
        id=card_id,
        kind="offer",
        title=title,
        category=category or "other",
        amount=price,
        currency=currency,
        shop=shop,
        found_on=today,
        expires_at=min(end, now + LIFETIME) if end else now + LIFETIME,
        reference=None if reference is None else Reference(reference, reference_kind),
        trust=trust,
        featured=featured,
        live=True,
        household_category=category or None,
        blocked_content=blocked or any(w in text for w in BLOCKED_WORDS),
        available=available,
        amount_label=label,
        product_code=code,
        ends_on=end.date() if end else None,
        summary=summary,
        posted_at=posted_at,
        hot=hot,
        picture=dict(LIVE_PICTURE),
        target={"kind": "trend", "id": card_id},
        source={"id": source.id, "name": shop, "url": link or None, "fetched_at": now.isoformat()},
    )
