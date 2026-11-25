"""Trend picker: candidates in, the cards worth a look today out. Pure, no I/O, no clock.

The gate, the score and the limits follow spec.md, "Gate, score and limits". Every number comes
from `pricing` or from a structured field of the candidate; nothing is read from text.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Any

from collections.abc import Sequence

from shopperbuddy import pricing
from shopperbuddy.config import TrendSettings
from shopperbuddy.catalog import Catalog
from shopperbuddy.deals import product_detail
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import Profile


@dataclass(frozen=True)
class Reference:
    amount: Decimal
    kind: str


@dataclass(frozen=True)
class Candidate:
    id: str
    kind: str
    title: str
    category: str
    amount: Decimal
    currency: str
    shop: str
    found_on: date
    expires_at: datetime
    reference: Reference | None
    trust: Decimal
    featured: bool
    live: bool
    household_category: str | None = None
    blocked_content: bool = False
    available: bool = True  # False for an item the source lists as out of stock
    amount_label: str = "total_cost"  # "offer_price" when delivery is not known
    product_code: str | None = None
    ends_on: date | None = None
    summary: str | None = None
    posted_at: datetime | None = None  # when the source posted the item (a live deal feed); None for samples
    hot: bool = False  # a live deal-feed post (community picked); kept without a reference price
    picture: dict[str, Any] = field(default_factory=dict)
    reasons: tuple[dict[str, str], ...] = ()  # extra reasons (deal, your_benefit); the picker adds saving and ends
    target: dict[str, str] = field(default_factory=dict)
    source: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TrendRules:
    """Everything `pick` needs besides the candidates. Build it with `from_settings`."""

    currency: str = "EUR"
    household_categories: tuple[str, ...] = ()
    thresholds: SavingThresholds = SavingThresholds()
    min_saving_amount: Decimal = Decimal("10.00")
    min_saving_share: Decimal = Decimal("0.05")
    weight_saving: Decimal = Decimal("0.60")
    weight_time: Decimal = Decimal("0.25")
    weight_featured: Decimal = Decimal("0.15")
    floor: Decimal = Decimal("0.30")
    max_cards: int = 6
    max_per_category: int = 2

    @classmethod
    def from_settings(
        cls, trends: TrendSettings, thresholds: SavingThresholds, currency: str
    ) -> TrendRules:
        return cls(
            currency=currency,
            household_categories=trends.household_categories,
            thresholds=thresholds,
            min_saving_amount=trends.min_saving_amount,
            min_saving_share=trends.min_saving_share,
            weight_saving=trends.weight_saving,
            weight_time=trends.weight_time,
            weight_featured=trends.weight_featured,
            floor=trends.floor,
            max_cards=trends.max_cards,
            max_per_category=trends.max_per_category,
        )


@dataclass(frozen=True)
class TrendCard:
    candidate: Candidate
    reasons: tuple[dict[str, str], ...]
    score: dict[str, str]
    total: Decimal  # unrounded score, for ordering
    saving: Decimal

    @property
    def id(self) -> str:
        return self.candidate.id

    @property
    def category(self) -> str:
        return self.candidate.category

    @property
    def sample(self) -> bool:
        return not self.candidate.live

    def to_json(self) -> dict[str, Any]:
        c = self.candidate
        ref = c.reference
        has_saving = ref is not None and self.saving > 0
        return {
            "id": c.id,
            "kind": c.kind,
            "title": c.title,
            "summary": c.summary,
            "picture": c.picture,
            "category": c.category,
            "amount": pricing.format_money(c.amount),
            "amount_label": c.amount_label,
            "currency": c.currency,
            "reference_amount": pricing.format_money(ref.amount) if ref is not None else None,
            "reference_kind": ref.kind if ref is not None else None,
            "saving_amount": pricing.format_money(pricing.display_saving(self.saving)) if has_saving else None,
            "saving_share": pricing.format_money(pricing.saving_share(self.saving, ref.amount)) if has_saving and ref else None,
            "shop": c.shop,
            "posted_at": c.posted_at.isoformat() if c.posted_at else None,
            "link": c.source.get("url"),
            "found_on": c.found_on.isoformat(),
            "ends_on": c.ends_on.isoformat() if c.ends_on else None,
            "expires_at": c.expires_at.isoformat(),
            "reasons": list(self.reasons),
            "score": self.score,
            "target": c.target,
            "source": c.source,
            "sample": self.sample,
        }


@dataclass(frozen=True)
class ReportLine:
    id: str
    result: str  # "kept" or the reason it was dropped


@dataclass(frozen=True)
class Picked:
    cards: tuple[TrendCard, ...]
    report: tuple[ReportLine, ...]


def _time_part(ends_on: date | None, today: date, posted_at: datetime | None = None) -> Decimal:
    """Ends soon (within 3 days 1, within 7 days 0.5); for an item without an end date, posted
    recently (today or yesterday 1, within 3 days 0.5). Otherwise 0."""
    if ends_on is not None:
        days = (ends_on - today).days
        return Decimal(1) if days <= 3 else Decimal("0.5") if days <= 7 else Decimal(0)
    if posted_at is not None:
        age = (today - posted_at.date()).days
        return Decimal(1) if age <= 1 else Decimal("0.5") if age <= 3 else Decimal(0)
    return Decimal(0)


def _posted(c: Candidate) -> float:
    return c.posted_at.timestamp() if c.posted_at else 0.0


def _gate(c: Candidate, rules: TrendRules, today: date) -> str | None:
    """The reason a candidate fails the gate, or None. Order follows the spec's numbering."""
    if c.amount <= 0:
        return "no_amount"
    if c.currency != rules.currency:
        return "currency"
    if not c.available:
        return "out_of_stock"
    if c.reference is None and not (c.live and c.hot):
        return "no_reference_price"  # a hot live deal without one is kept, scored on time and featured
    if c.ends_on is not None and c.ends_on < today:
        return "ended"
    if c.reference is not None:
        saving = pricing.saving_against(c.reference.amount, c.amount)
        if not pricing.is_real_saving(saving, c.reference.amount, rules.min_saving_amount, rules.min_saving_share):
            return "small_saving"
    if c.live and c.kind == "offer":
        if c.household_category not in rules.household_categories:
            return "category"
        if c.blocked_content:
            return "blocked_content"
    return None


def _dedupe(alive: list[Candidate]) -> tuple[list[Candidate], set[str]]:
    """Drop duplicates (same product code, or same shop and title); the more trusted, then the
    cheaper, stays."""
    kept: list[Candidate] = []
    dropped: set[str] = set()
    for c in sorted(alive, key=lambda x: (-x.trust, x.amount)):
        if any(_same(c, k) for k in kept):
            dropped.add(c.id)
        else:
            kept.append(c)
    return kept, dropped


def _same(a: Candidate, b: Candidate) -> bool:
    if a.product_code is not None and a.product_code == b.product_code:
        return True
    return (a.shop.casefold(), a.title.casefold()) == (b.shop.casefold(), b.title.casefold())


def _card(c: Candidate, rules: TrendRules, today: date) -> TrendCard:
    ref = c.reference  # None only for a hot live deal (the gate dropped the others)
    saving = pricing.saving_against(ref.amount, c.amount) if ref is not None else Decimal(0)
    parts = {
        "saving": pricing.saving_part(saving, ref.amount, rules.thresholds) if ref is not None else Decimal(0),
        "time": _time_part(c.ends_on, today, c.posted_at if c.hot else None),
        "featured": Decimal(1) if c.featured else Decimal(0),
    }
    total = c.trust * (
        rules.weight_saving * parts["saving"]
        + rules.weight_time * parts["time"]
        + rules.weight_featured * parts["featured"]
    )
    score = {
        "total": pricing.format_money(total),
        **{k: pricing.format_money(v) for k, v in parts.items()},
        "trust": pricing.format_money(c.trust),
    }
    reasons: list[dict[str, str]] = [
        *([{"kind": "saving", "amount": pricing.format_money(pricing.display_saving(saving)), "against": ref.kind}]
          if ref is not None else []),
        *c.reasons,
    ]
    if c.ends_on is not None:
        reasons.append({"kind": "ends", "date": c.ends_on.isoformat()})
    return TrendCard(c, tuple(reasons), score, total, saving)


def pick(candidates: Sequence[Candidate], rules: TrendRules, today: date) -> Picked:
    """The trend cards worth a look on `today`, and one report line per candidate.

    Steps: the gate, duplicates, the score floor, one kind per set (live beats sample), then
    the per-category and total limits. A dropped candidate carries exactly one reason.
    """
    result: dict[str, str] = {}
    alive: list[Candidate] = []
    for c in candidates:
        reason = _gate(c, rules, today)
        if reason:
            result[c.id] = reason
        else:
            alive.append(c)
    alive, duplicates = _dedupe(alive)
    result.update({i: "duplicate" for i in duplicates})
    cards = [_card(c, rules, today) for c in alive]
    for card in [k for k in cards if k.total < rules.floor]:
        result[card.id] = "below_floor"
    cards = [k for k in cards if k.total >= rules.floor]
    if any(not k.sample for k in cards):
        for card in [k for k in cards if k.sample]:
            result[card.id] = "sample_hidden_by_live"
        cards = [k for k in cards if not k.sample]
    cards.sort(key=lambda k: (-k.total, -k.saving, -_posted(k.candidate), k.candidate.title))
    shown: list[TrendCard] = []
    per_category: dict[str, int] = {}
    for card in cards:
        if per_category.get(card.category, 0) >= rules.max_per_category:
            result[card.id] = "category_full"
        elif len(shown) >= rules.max_cards:
            result[card.id] = "over_limit"
        else:
            shown.append(card)
            per_category[card.category] = per_category.get(card.category, 0) + 1
            result[card.id] = "kept"
    return Picked(tuple(shown), tuple(ReportLine(c.id, result[c.id]) for c in candidates))


SAMPLE_SOURCE = {"id": "sample", "name": "Sample catalog", "url": None, "fetched_at": None}
SAMPLE_LIFETIME = timedelta(hours=24)


def catalog_candidates(
    catalog: Catalog,
    profile: Profile,
    today: date,
    now: datetime,
    thresholds: SavingThresholds = SavingThresholds(),
) -> list[Candidate]:
    """One candidate per catalog product with offers, from today's deal for this profile.

    The benefits question is skipped (as the product page does). The amount is the best total,
    the reference the next shop's total; a product sold by one shop has no reference.
    Only the sample gives catalog candidates: a snapshot's offers come from feeds that are trend
    sources of their own, and these cards say they are sample cards.
    """
    if not catalog.sample:
        return []
    public = {b.id: b.name for b in catalog.deals}
    held = {b.id: b.name for b in catalog.shop_benefits if b.id in profile.held_benefit_ids}
    candidates: list[Candidate] = []
    for product in catalog.products:
        detail = product_detail(catalog, product.id, profile, today, thresholds)
        if detail is None:
            continue
        deal = detail.deal
        used = [s.benefit_id for s in deal.breakdown if s.benefit_id is not None]
        reasons = tuple(
            [{"kind": "deal", "name": public[i]} for i in used if i in public]
            + [{"kind": "your_benefit", "name": held[i]} for i in used if i in held]
        )
        candidates.append(
            Candidate(
                id=f"sample:{product.id}",
                kind="product",
                title=product.name,
                category=product.category,
                amount=deal.best.total_cost,
                currency=deal.currency,
                shop=deal.best.shop,
                found_on=deal.best.found_on,
                expires_at=now + SAMPLE_LIFETIME,
                reference=Reference(deal.others[0].total_cost, "next_shop") if deal.others else None,
                trust=Decimal(1),
                featured=any(i in public for i in used),
                live=False,
                picture={"icon": product.icon, "tint": product.tint, "image": None},
                reasons=reasons,
                target={"kind": "product", "id": product.id},
                source=SAMPLE_SOURCE,
            )
        )
    return candidates


if __name__ == "__main__":  # `python -m shopperbuddy.trends refresh`
    import sys

    from shopperbuddy.trend_store import main

    sys.exit(main())
