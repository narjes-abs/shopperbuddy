"""Sample catalog: products, shops, offers and benefits, read from packaged JSON."""

from __future__ import annotations

import json
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from importlib import resources
from typing import Any, cast

from shopperbuddy import pricing


@dataclass(frozen=True)
class Product:
    id: str
    name: str
    aliases: tuple[str, ...]
    category: str
    icon: str
    tint: int
    metrics: dict[str, int]


@dataclass(frozen=True)
class Shop:
    id: str
    name: str
    url: str


@dataclass(frozen=True)
class CatalogOffer:
    offer: pricing.Offer
    delivery_days: int


@dataclass(frozen=True)
class Catalog:
    currency: str
    country: str
    categories: dict[str, dict[str, object]]
    products: tuple[Product, ...]
    shops: tuple[Shop, ...]
    offers: tuple[CatalogOffer, ...]
    deals: tuple[pricing.Benefit, ...]
    shop_benefits: tuple[pricing.Benefit, ...]
    stacking_rules: dict[str, pricing.StackingRule]
    # True only for the packaged sample: reference data whose price dates are fixed, so they never
    # count as stale. Fails closed: any other catalog gets the stale-price warning.
    sample: bool = False

    def find_product(self, text: str) -> Product | None:
        """Match id, name or alias, case-insensitive, also inside a longer text."""
        needle = text.casefold()
        best: tuple[int, Product] | None = None
        for product in self.products:
            for name in (product.id, product.name, *product.aliases):
                if name.casefold() in needle and (best is None or len(name) > best[0]):
                    best = (len(name), product)
        return best[1] if best else None

    def product(self, product_id: str) -> Product | None:
        return next((p for p in self.products if p.id == product_id), None)

    def find_category(self, text: str) -> str | None:
        """First category with a keyword that is a substring of `text`."""
        needle = text.casefold()
        for category, spec in self.categories.items():
            keywords = cast("list[str]", spec["keywords"])
            if any(k.casefold() in needle for k in keywords):
                return category
        return None

    def offers_for(self, product_id: str) -> tuple[CatalogOffer, ...]:
        return tuple(o for o in self.offers if o.offer.product_id == product_id)

    def shop(self, name: str) -> Shop:
        for shop in self.shops:
            if shop.name == name:
                return shop
        raise KeyError(name)


def _benefit(raw: dict[str, Any]) -> pricing.Benefit:
    return pricing.Benefit(
        id=raw["id"],
        name=raw["name"],
        kind=raw["kind"],
        shop=raw.get("shop"),
        amount=Decimal(raw.get("amount", "0")),
        rate=Decimal(raw.get("rate", "0")),
        point_value=Decimal(raw.get("point_value", "0")),
        partners=frozenset(raw.get("partners", [])),
    )


CURRENCY_SIGN = {"EUR": "€"}


def benefit_label(benefit: pricing.Benefit, currency: str) -> str:
    """Where it counts and what it gives, from the data: "ShoeBox club coupon · €5 off"."""
    sign = CURRENCY_SIGN.get(currency, f"{currency} ")
    if benefit.kind == "coupon":
        gives = f"{sign}{benefit.amount.normalize():f} off"
    elif benefit.kind == "cashback":
        gives = f"{(benefit.rate * 100).normalize():f}% back"
    else:
        point = "point" if benefit.rate == 1 else "points"
        gives = f"{benefit.rate.normalize():f} {point} per {sign}1"
    if benefit.partners:
        return f"{benefit.name} · {gives} at {', '.join(sorted(benefit.partners))}"
    if benefit.shop is None:
        return f"{benefit.name} · {gives}"
    return f"{benefit.shop} {benefit.name[:1].lower()}{benefit.name[1:]} · {gives}"


@cache
def load_catalog() -> Catalog:
    """Read the packaged `sample_catalog.json` once per process.

    shortcut: the packaged file is the only source and never changes at run time; the
    catalog is read-only, so one shared instance is safe.
    """
    text = resources.files("shopperbuddy").joinpath("sample_catalog.json").read_text("utf-8")
    raw = json.loads(text)
    return Catalog(
        currency=raw["currency"],
        country=raw["country"],
        categories=raw["categories"],
        products=tuple(
            Product(
                id=p["id"],
                name=p["name"],
                aliases=tuple(p["aliases"]),
                category=p["category"],
                icon=p["icon"],
                tint=p["tint"],
                metrics=p["metrics"],
            )
            for p in raw["products"]
        ),
        shops=tuple(Shop(s["id"], s["name"], s["url"]) for s in raw["shops"]),
        offers=tuple(
            CatalogOffer(
                offer=pricing.Offer(
                    product_id=o["product_id"],
                    shop=o["shop"],
                    price=Decimal(o["price"]),
                    shipping=Decimal(o["shipping"]),
                    found_on=date.fromisoformat(o["found_on"]),
                ),
                delivery_days=o["delivery_days"],
            )
            for o in raw["offers"]
        ),
        deals=tuple(_benefit(d) for d in raw["deals"]),
        shop_benefits=tuple(_benefit(b) for b in raw["shop_benefits"]),
        stacking_rules={
            k: pricing.StackingRule(frozenset(v)) for k, v in raw["stacking_rules"].items()
        },
        sample=True,
    )
