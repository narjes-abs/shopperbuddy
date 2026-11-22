"""Cards the agent returns to the client."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from shopperbuddy.pricing import BreakdownStep


def _money(amount: Decimal) -> str:
    return f"{amount:.2f}"


@dataclass(frozen=True)
class ProductRef:
    id: str
    name: str
    category: str
    icon: str
    tint: int

    def to_json(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "category": self.category,
            "icon": self.icon,
            "tint": self.tint,
        }


@dataclass(frozen=True)
class ShopTotal:
    shop: str
    url: str
    total_cost: Decimal
    arrives_on: date
    found_on: date

    def to_json(self) -> dict[str, Any]:
        return {
            "shop": self.shop,
            "url": self.url,
            "total_cost": _money(self.total_cost),
            "arrives_on": self.arrives_on.isoformat(),
            "found_on": self.found_on.isoformat(),
        }


@dataclass(frozen=True)
class DealCard:
    product: ProductRef
    best: ShopTotal
    breakdown: tuple[BreakdownStep, ...]
    unconfirmed_stacking: bool
    chips: tuple[str, ...]
    shops_checked: int
    runner_up: ShopTotal | None
    others: tuple[ShopTotal, ...]
    currency: str
    saving: Decimal = Decimal("0")
    big_saving: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "type": "deal",
            "product": self.product.to_json(),
            "best": self.best.to_json(),
            "breakdown": [
                {"description": b.description, "amount": _money(b.amount)} for b in self.breakdown
            ],
            "unconfirmed_stacking": self.unconfirmed_stacking,
            "chips": list(self.chips),
            "shops_checked": self.shops_checked,
            "runner_up": self.runner_up.to_json() if self.runner_up else None,
            "others": [o.to_json() for o in self.others],
            "currency": self.currency,
            "saving": _money(self.saving),
            "big_saving": self.big_saving,
            "sample": True,
        }


@dataclass(frozen=True)
class QuestionChoice:
    label: str
    benefit_ids: tuple[str, ...]


@dataclass(frozen=True)
class QuestionCard:
    product: ProductRef
    choices: tuple[QuestionChoice, ...]
    text: str = "Do you have one of these discounts?"

    def to_json(self) -> dict[str, Any]:
        return {
            "type": "question",
            "product": self.product.to_json(),
            "text": self.text,
            "choices": [
                {"label": c.label, "benefit_ids": list(c.benefit_ids)} for c in self.choices
            ],
        }


@dataclass(frozen=True)
class CompareItem:
    product: ProductRef
    chips: tuple[str, ...]
    total_cost: Decimal
    shop: str
    best_fit: bool
    over_budget: bool
    reason: str
    deal: DealCard

    def to_json(self) -> dict[str, Any]:
        return {
            "product": self.product.to_json(),
            "chips": list(self.chips),
            "total_cost": _money(self.total_cost),
            "shop": self.shop,
            "best_fit": self.best_fit,
            "over_budget": self.over_budget,
            "reason": self.reason,
            "deal": self.deal.to_json(),
        }


@dataclass(frozen=True)
class CompareCard:
    need: str
    budget: Decimal | None
    metrics: tuple[str, ...]
    items: tuple[CompareItem, ...]
    currency: str

    def to_json(self) -> dict[str, Any]:
        return {
            "type": "compare",
            "need": self.need,
            "budget": _money(self.budget) if self.budget is not None else None,
            "metrics": list(self.metrics),
            "items": [i.to_json() for i in self.items],
            "currency": self.currency,
            "sample": True,
        }
