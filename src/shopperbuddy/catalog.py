"""The catalog: products, shops, offers and benefits.

Products, categories and benefits always come from the packaged sample. Offers come from the sample,
or from an offer snapshot file (`snapshot.py` writes it) when one is configured.
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from functools import cache
from importlib import resources
from pathlib import Path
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
    """An offer with what the source said about it.

    `shipping_known` False means the source gives no shipping cost: `offer.shipping` is 0.00, the
    best case, and the card JSON carries `shipping_confirmed: false` (the Streamlit client does not
    draw it yet).
    `delivery_days` None means the source gives no delivery time. `link` is the page the price was
    read on; None sends the shopper to the shop's own url.
    """

    offer: pricing.Offer
    delivery_days: int | None
    source: str = "sample"
    link: str | None = None
    shipping_known: bool = True


@dataclass(frozen=True)
class CashbackRate:
    """What a cashback or points portal pays at one shop, as the portal states it.

    `unit` is "percent" (of the price), "eur" (a fixed amount), "points_per_eur" (points per euro
    spent), "points" (a fixed number of points) or "other" (no number, such as "Viele Extra-Punkte").
    `value` is None for "other". `up_to` True means the best case ("Bis zu 6%"). Points are not
    turned into euro here, and no rate enters Total cost.
    """

    portal: str
    shop: str
    unit: str
    value: Decimal | None
    up_to: bool
    text: str
    found_on: date
    link: str


def shop_key(name: str) -> str:
    """A shop name for exact matching: case and punctuation dropped, a trailing ".de" dropped
    ("notebooksbilliger.de" and "Notebooksbilliger" match; "Otto" and "OTTO Office" do not)."""
    name = re.sub(r"\.de$", "", name.strip().casefold())
    return re.sub(r"[^0-9a-zäöüß]", "", name)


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
    # Changes whenever the offers or cashback rates change: "sample" for the packaged sample, a
    # content hash for a snapshot. Clients compare it to tell that new offer data arrived.
    version: str = "sample"
    # Cashback and points rates per shop, from the snapshot's cashback portals (none in the sample).
    cashback: tuple[CashbackRate, ...] = ()

    def cashback_for(self, shop: str) -> list[CashbackRate]:
        """Every portal's rate for this shop, matched by exact `shop_key`, sorted by portal."""
        key = shop_key(shop)
        found = [r for r in self.cashback if shop_key(r.shop) == key]
        return sorted(found, key=lambda r: (r.portal, r.unit))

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

    def offer_url(self, offer: CatalogOffer) -> str:
        return offer.link or self.shop(offer.offer.shop).url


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


def _offer(raw: dict[str, Any]) -> CatalogOffer:
    shipping = raw.get("shipping")
    return CatalogOffer(
        offer=pricing.Offer(
            product_id=raw["product_id"],
            shop=raw["shop"],
            price=Decimal(raw["price"]),
            shipping=Decimal("0.00") if shipping is None else Decimal(shipping),
            found_on=date.fromisoformat(raw["found_on"]),
        ),
        delivery_days=raw.get("delivery_days"),
        source=raw.get("source", "sample"),
        link=raw.get("link"),
        shipping_known=shipping is not None,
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


def _rate(raw: dict[str, Any]) -> CashbackRate:
    return CashbackRate(
        portal=raw["portal"], shop=raw["shop"], unit=raw["unit"],
        value=None if raw.get("value") is None else Decimal(raw["value"]), up_to=bool(raw.get("up_to")),
        text=raw.get("text", ""), found_on=date.fromisoformat(raw["found_on"]), link=raw.get("link", ""),
    )


def offers_version(offers: list[dict[str, Any]], cashback: list[dict[str, Any]] | None = None) -> str:
    """A short content hash of a snapshot's offers and cashback rates: equal data, equal version."""
    payload: object = {"offers": offers, "cashback": cashback} if cashback else offers
    text = json.dumps(payload, sort_keys=True, separators=(",", ":"))
    return "snapshot-" + hashlib.sha256(text.encode()).hexdigest()[:12]


@cache
def load_catalog(snapshot: Path | None = None) -> Catalog:
    """The packaged sample, read once per process; with `snapshot`, its offers replace the sample's.

    Snapshot offers never mix with the sample's made-up shops: a snapshot catalog holds only the
    snapshot's offers and shops, and is not a sample (so its price dates count for staleness).
    shortcut: read once per process; a new snapshot is seen after the API restarts.
    """
    text = resources.files("shopperbuddy").joinpath("sample_catalog.json").read_text("utf-8")
    raw = json.loads(text)
    shops = tuple(Shop(s["id"], s["name"], s["url"]) for s in raw["shops"])
    offers = tuple(_offer(o) for o in raw["offers"])
    version = "sample"
    cashback: tuple[CashbackRate, ...] = ()
    if snapshot is not None:
        if not snapshot.exists():
            raise ValueError(f"[paths] snapshot {snapshot} does not exist: run scripts/snapshot_deals.py first")
        taken = json.loads(snapshot.read_text("utf-8"))
        if taken["country"] != raw["country"] or taken["currency"] != raw["currency"]:
            raise ValueError(f"{snapshot}: country and currency must be {raw['country']} and {raw['currency']}")
        shops = tuple(Shop(s["id"], s["name"], s["url"]) for s in taken["shops"])
        offers = tuple(_offer(o) for o in taken["offers"])
        cashback = tuple(_rate(r) for r in taken.get("cashback", []))
        version = offers_version(taken["offers"], taken.get("cashback"))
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
        shops=shops,
        offers=offers,
        deals=tuple(_benefit(d) for d in raw["deals"]),
        shop_benefits=tuple(_benefit(b) for b in raw["shop_benefits"]),
        stacking_rules={
            k: pricing.StackingRule(frozenset(v)) for k, v in raw["stacking_rules"].items()
        },
        sample=snapshot is None,
        version=version,
        cashback=cashback,
    )
