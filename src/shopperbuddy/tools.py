"""Agent tools: thin wrappers over `deals`; every number comes from code (ADR 0002)."""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable, Mapping, Sequence
from types import MappingProxyType
from datetime import UTC, date, datetime
from decimal import Decimal, InvalidOperation
from typing import Any

from langchain_core.tools import BaseTool, tool

from shopperbuddy.catalog import Catalog
from shopperbuddy.conversations import stamp
from shopperbuddy.deal_cache import DealCache, deal_key, stale_warning
from shopperbuddy.cards import DealCard, ProductRef
from shopperbuddy.deals import (
    UnknownMetric,
    deal_search,
    discover,
    pending_benefits_question,
    product_ref,
    total_cost_for,
)
from shopperbuddy.pricing import Benefit, SavingThresholds, format_money
from shopperbuddy.profile import ProfileStore

# Which tools each goal's agent may use (the router picks the goal; see `agent.build_graph`).
GOAL_TOOLS: dict[str, tuple[str, ...]] = {
    "deal": (
        "get_product",
        "get_cached_deal",
        "get_offers",
        "get_price_history",
        "get_deals",
        "get_shop_benefits",
        "compute_total_cost",
        "save_deal",
    ),
    "discover": ("search_products",),
}

# Every tool the config can switch on or off (`[tools]`).
TOOL_NAMES: frozenset[str] = frozenset(n for names in GOAL_TOOLS.values() for n in names) | {
    "deal_search"
}

# Result types of the steps before the card: never streamed as results, never history cards.
STEP_TYPES = {"unknown_metric", "product", "offers", "deals", "benefits", "cache_miss", "saved", "price_history"}

SEARCH_HELP = (
    "Suggest products from the catalog for a need. Propose the metrics that matter for the need "
    "and pass them as `metrics` (full list of names); leave it out to use the defaults. When the "
    "shopper adds or drops a metric, pass the metrics of the last list plus or minus that one. "
    "Metrics by category: {metrics}."
)

NOT_FOUND = {"type": "none", "message": "Not in the sample catalog."}


def check_tool_switches(tools_enabled: Mapping[str, bool]) -> None:
    """Raise a ValueError naming the setting when `[tools]` names a tool that does not exist."""
    for name in tools_enabled:
        if name not in TOOL_NAMES:
            raise ValueError(
                f"[tools] {name} (tools.{name}) is not a tool; known: {', '.join(sorted(TOOL_NAMES))}"
            )


def make_tools(
    catalog: Catalog,
    profile_store: ProfileStore,
    today_fn: Callable[[], date],
    thresholds: SavingThresholds = SavingThresholds(),
    deal_cache: DealCache | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    fresh_hours: int = 24,
    stale_after_days: int = 3,
    default_metrics: Mapping[str, Sequence[str]] = MappingProxyType({}),
    tools_enabled: Mapping[str, bool] = MappingProxyType({}),
) -> list[BaseTool]:
    """The tools. The profile is read at call time, so changes apply at once.

    The cache tools (`get_cached_deal`, `save_deal`, `get_price_history`) use `deal_cache`, by
    default a cache in the profile's SQLite file. `now_fn` is the clock for the cache, `today_fn`
    for price dates. Prices of a sample catalog are reference data and never count as stale.
    """

    check_tool_switches(tools_enabled)

    @tool("deal_search")
    def deal_search_tool(product: str) -> str:
        """Find the lowest total cost for one named product."""
        card = deal_search(catalog, product, profile_store.load(), today_fn(), thresholds)
        return json.dumps(NOT_FOUND if card is None else with_warning(card.to_json()))

    metric_help = "; ".join(
        f"{name}: {', '.join(m['label'] for m in spec['metrics'].values())}"  # type: ignore[attr-defined]
        for name, spec in catalog.categories.items()
    )

    @tool("search_products", description=SEARCH_HELP.format(metrics=metric_help))
    def search_products_tool(
        need: str, budget: str | None = None, metrics: list[str] | None = None
    ) -> str:
        """Suggest products for a need (the description above is the one the model sees)."""
        try:
            limit = Decimal(budget) if budget else None
        except InvalidOperation:
            limit = None  # shortcut: an unreadable budget means no budget, not an error
        try:
            card = discover(
                catalog, need, limit, profile_store.load(), today_fn(), thresholds, metrics, default_metrics
            )
        except UnknownMetric as unknown:
            return json.dumps({"type": "unknown_metric", "available": list(unknown.available)})
        return json.dumps(NOT_FOUND if card is None else card.to_json())

    @tool("get_product")
    def get_product_tool(query: str) -> str:
        """Find one product in the catalog by name; returns its id."""
        product = catalog.find_product(query)
        if product is None:
            return json.dumps(NOT_FOUND)
        ref: ProductRef = product_ref(product)
        return json.dumps({"type": "product", "product": ref.to_json()})

    @tool("get_offers")
    def get_offers_tool(product_id: str) -> str:
        """List every shop's price, shipping and price date for one product id.

        Do not add these up; call compute_total_cost for the total.
        """
        offers = catalog.offers_for(product_id)
        if not offers:
            return json.dumps(NOT_FOUND)
        rows = [
            {
                "shop": o.offer.shop,
                "price": format_money(o.offer.price),
                "shipping": format_money(o.offer.shipping),
                "found_on": o.offer.found_on.isoformat(),
            }
            for o in offers
        ]
        return json.dumps({"type": "offers", "product_id": product_id, "offers": rows})

    def sellers_of(product_id: str) -> set[str]:
        return {o.offer.shop for o in catalog.offers_for(product_id)}

    def benefit_value(b: Benefit) -> dict[str, str]:
        if b.kind == "coupon":
            return {"amount": format_money(b.amount)}
        if b.kind == "points":
            return {"rate": str(b.rate), "point_value": format_money(b.point_value)}
        return {"rate": str(b.rate)}

    def benefit_rows(items: Iterable[Benefit], sellers: set[str]) -> list[dict[str, str | None]]:
        return [
            {
                "id": b.id,
                "name": b.name,
                "kind": b.kind,
                "shop": b.shop,
                **benefit_value(b),
            }
            for b in items
            if b.shop is None or b.shop in sellers
        ]

    @tool("get_deals")
    def get_deals_tool(product_id: str) -> str:
        """List the public deals (coupon codes) at the shops that sell one product id."""
        sellers = sellers_of(product_id)
        if not sellers:
            return json.dumps(NOT_FOUND)
        rows = benefit_rows(catalog.deals, sellers)
        return json.dumps({"type": "deals", "product_id": product_id, "deals": rows})

    @tool("get_shop_benefits")
    def get_shop_benefits_tool(product_id: str) -> str:
        """List the account benefits (such as a student discount or card cashback) at those shops.

        Whether the shopper holds one is decided by compute_total_cost, not here.
        """
        sellers = sellers_of(product_id)
        if not sellers:
            return json.dumps(NOT_FOUND)
        rows = benefit_rows(catalog.shop_benefits, sellers)
        return json.dumps({"type": "benefits", "product_id": product_id, "benefits": rows})

    @tool("compute_total_cost")
    def compute_total_cost_tool(product_id: str) -> str:
        """Compute the lowest total cost for one product id (the pricing module does the math)."""
        product = catalog.product(product_id)
        card = (
            None
            if product is None
            else total_cost_for(catalog, product, profile_store.load(), today_fn(), thresholds)
        )
        return json.dumps(NOT_FOUND if card is None else with_warning(card.to_json()))

    def with_warning(card: dict[str, Any]) -> dict[str, Any]:
        """Add `warning` to a deal card: the stale-price text, or None. Other cards pass through."""
        if card.get("type") == "deal":
            best = card["best"]
            card["warning"] = (
                None
                if catalog.sample
                else stale_warning(
                    best["shop"], date.fromisoformat(best["found_on"]), today_fn(), stale_after_days
                )
            )
        return card

    cache = deal_cache or DealCache(profile_store.path)

    def key_of(product_id: str) -> str:
        return deal_key(product_id, profile_store.load().held_benefit_ids)

    @tool("get_cached_deal")
    def get_cached_deal_tool(product_id: str) -> str:
        """Reuse the fresh cached deal for one product id, if there is one."""
        product = catalog.product(product_id)
        asked = product is not None and pending_benefits_question(
            catalog, product, profile_store.load()
        )
        hit = None if asked else cache.cached_deal(key_of(product_id), now_fn(), fresh_hours)
        if hit is None:
            return json.dumps({"type": "cache_miss", "product_id": product_id})
        card = {**hit.card, "cached": True, "cached_at": stamp(hit.saved_at)}
        return json.dumps(with_warning(card))

    @tool("save_deal")
    def save_deal_tool(product_id: str) -> str:
        """Keep the best deal for one product id for later questions (call after compute_total_cost)."""
        product = catalog.product(product_id)
        if product is None:
            return json.dumps(NOT_FOUND)
        card = total_cost_for(catalog, product, profile_store.load(), today_fn(), thresholds)
        if not isinstance(card, DealCard):  # no deal yet (benefits question open): keep nothing
            return json.dumps({"type": "saved", "saved": False, "product_id": product_id})
        cache.save_deal(key_of(product_id), card.to_json(), now_fn())
        cache.record_prices(o.offer for o in catalog.offers_for(product_id))
        return json.dumps({"type": "saved", "saved": True, "product_id": product_id})

    @tool("get_price_history")
    def get_price_history_tool(product_id: str) -> str:
        """List the prices seen before for one product id (empty until a deal for it was saved)."""
        if catalog.product(product_id) is None:
            return json.dumps(NOT_FOUND)
        points = [
            {"shop": p.shop, "price": format_money(p.price), "found_on": p.found_on.isoformat()}
            for p in cache.price_history(product_id)
        ]
        return json.dumps({"type": "price_history", "product_id": product_id, "points": points})

    everything = [
        get_cached_deal_tool,
        save_deal_tool,
        get_price_history_tool,
        get_product_tool,
        get_offers_tool,
        get_deals_tool,
        get_shop_benefits_tool,
        compute_total_cost_tool,
        deal_search_tool,
        search_products_tool,
    ]
    return [t for t in everything if tools_enabled.get(t.name, True)]
