"""Agent tools: thin wrappers over `deals`; every number comes from code (ADR 0002)."""

from __future__ import annotations

import json
from dataclasses import replace
from collections.abc import Callable, Iterable, Mapping, Sequence
from types import MappingProxyType
from datetime import UTC, date, datetime
from typing import Annotated, Any

from langchain_core.messages import HumanMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import BaseTool, tool
from langgraph.prebuilt import InjectedState
from langgraph.types import interrupt

from shopperbuddy.catalog import Catalog, Product
from shopperbuddy.conversations import stamp
from shopperbuddy.deal_cache import DealCache, deal_key, stale_warning
from shopperbuddy.cards import DealCard, ProductRef
from shopperbuddy.deals import (
    UnknownMetric,
    deal_search,
    discover,
    parse_amount,
    pending_benefits_question,
    product_ref,
    total_cost_for,
)
from shopperbuddy.pricing import Benefit, SavingThresholds, format_money
from shopperbuddy.open_catalog import MAX_RESULTS, OpenCatalog
from shopperbuddy.memory import SCOPES, MemoryStore, memory_question, rescope, resolve_subject, should_ask
from shopperbuddy.profile import ProfileStore
from shopperbuddy.settings_registry import (
    SettingError,
    SettingsEditor,
    SettingsStore,
    describe_settings,
)

# Which tools each goal's agent may use (the router picks the goal; see `agent.build_graph`).
GOAL_TOOLS: dict[str, tuple[str, ...]] = {
    "deal": (
        "get_product",
        "get_cached_deal",
        "get_offers",
        "get_price_history",
        "get_deals",
        "get_shop_benefits",
        "get_trend",
        "compute_total_cost",
        "save_deal",
        "recall",
        "remember",
        "move_memory",
        "update_setting",
    ),
    "discover": ("search_products", "recall", "remember", "move_memory", "update_setting"),
    "profile": ("recall", "remember", "move_memory", "update_setting"),
}

# Every tool the config can switch on or off (`[tools]`).
TOOL_NAMES: frozenset[str] = frozenset(n for names in GOAL_TOOLS.values() for n in names) | {
    "deal_search"
}

# Result types of the steps before the card: never streamed as results, never history cards.
STEP_TYPES = {"unknown_metric", "product", "offers", "deals", "benefits", "cache_miss", "saved", "price_history", "memories", "remembered", "skipped", "setting_changed", "setting_suggested", "tool_invalid"}

SEARCH_HELP = (
    "Suggest products from the catalog for a need. Propose the metrics that matter for the need "
    "and pass them as `metrics` (full list of names); leave it out to use the defaults. "
    "`budget` is the most the shopper will pay, a number such as 300; leave it out when they "
    "named none. When the shopper adds or drops a metric, pass the metrics of the last list plus "
    "or minus that one, and the budget of the last list again. Metrics by category: {metrics}. For a need outside these "
    "categories, also pass `search`: the product type as shops in {country} name it, in their "
    "language; products are then looked up in the price sources and compared by total cost only."
)

NOT_FOUND = {"type": "none", "message": "Not in the catalog, and no price source lists it."}

UPDATE_SETTING_HELP = (
    "Change one item of the shopper's Settings. mode 'apply' only when the shopper plainly states "
    "it in their latest message; then pass `quote`, their own words copied exactly. Otherwise (a "
    "hint, a guess, something from an earlier turn) use mode 'suggest': the shopper accepts it in "
    "the app. op: add or remove for lists, set to replace a value (a list too). `reason` is one "
    "short sentence for the shopper. For held_benefit_ids use benefit ids from get_shop_benefits. "
    "Keys: {settings}."
)
QUOTE_MIN = 4


def _plain(text: str) -> str:
    return " ".join(text.split()).casefold()


def said_in_latest_message(quote: str, messages: Sequence[Any]) -> bool:
    """True when `quote` appears in the shopper's latest message (case and spacing ignored)."""
    latest = next((m for m in reversed(messages) if isinstance(m, HumanMessage)), None)
    if latest is None or not isinstance(latest.content, str):
        return False
    wanted = _plain(quote)
    return len(wanted) >= QUOTE_MIN and wanted in _plain(latest.content)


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
    memory_store: MemoryStore | None = None,
    trend_card: Callable[[str], dict[str, Any] | None] = lambda card_id: None,
    open_catalog: OpenCatalog | None = None,
) -> list[BaseTool]:
    """The tools. The profile is read at call time, so changes apply at once.

    The cache tools (`get_cached_deal`, `save_deal`, `get_price_history`) use `deal_cache`, by
    default a cache in the profile's SQLite file. `now_fn` is the clock for the cache, `today_fn`
    for price dates. Prices of a sample catalog are reference data and never count as stale.
    """

    check_tool_switches(tools_enabled)

    def cat() -> Catalog:
        """The catalog of this moment: with an open catalog, it grows as products are looked up."""
        return catalog if open_catalog is None else open_catalog.current()

    def look_up(query: str, limit: int = 1) -> list[Product]:
        return [] if open_catalog is None else open_catalog.find(query, limit)

    @tool("deal_search")
    def deal_search_tool(product: str) -> str:
        """Find the lowest total cost for one named product."""
        card = deal_search(cat(), product, profile_store.load(), today_fn(), thresholds)
        if card is None and (found := look_up(product)):
            card = total_cost_for(cat(), found[0], profile_store.load(), today_fn(), thresholds)
        return json.dumps(NOT_FOUND if card is None else with_warning(card.to_json()))

    metric_help = "; ".join(
        f"{name}: {', '.join(m['label'] for m in spec['metrics'].values())}"  # type: ignore[attr-defined]
        for name, spec in catalog.categories.items()
    )

    @tool("search_products", description=SEARCH_HELP.format(metrics=metric_help, country=catalog.country))
    def search_products_tool(
        need: str, budget: str | float | None = None, metrics: list[str] | None = None, search: str | None = None
    ) -> str:
        """Suggest products for a need (the description above is the one the model sees)."""
        written = "" if budget is None else str(budget).strip()
        limit = parse_amount(written) if written else None
        if written and limit is None:
            return json.dumps({"type": "tool_invalid", "message": "budget must be an amount such as 300, or left out"})
        try:
            card = discover(
                cat(), need, limit, profile_store.load(), today_fn(), thresholds, metrics, default_metrics
            )
            if card is None and (found := look_up(search or need, MAX_RESULTS)):
                card = discover(
                    cat(), need, limit, profile_store.load(), today_fn(), thresholds, looked_up=found
                )
        except UnknownMetric as unknown:
            return json.dumps({"type": "unknown_metric", "available": list(unknown.available)})
        return json.dumps(NOT_FOUND if card is None else card.to_json())

    @tool("get_product")
    def get_product_tool(query: str) -> str:
        """Find one product in the catalog by name; returns its id."""
        product = cat().find_product(query) or next(iter(look_up(query)), None)
        if product is None:
            return json.dumps(NOT_FOUND)
        ref: ProductRef = product_ref(product)
        return json.dumps({"type": "product", "product": ref.to_json()})

    @tool("get_offers")
    def get_offers_tool(product_id: str) -> str:
        """List every shop's price, shipping and price date for one product id.

        Do not add these up; call compute_total_cost for the total.
        """
        offers = cat().offers_for(product_id)
        if not offers:
            return json.dumps(NOT_FOUND)
        rows = [
            {
                "shop": o.offer.shop,
                "price": format_money(o.offer.price),
                "shipping": format_money(o.offer.shipping) if o.shipping_known else "unknown",
                "found_on": o.offer.found_on.isoformat(),
                "source": o.source,
            }
            for o in offers
        ]
        return json.dumps({"type": "offers", "product_id": product_id, "offers": rows})

    def sellers_of(product_id: str) -> set[str]:
        return {o.offer.shop for o in cat().offers_for(product_id)}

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
            if any(b.applies_at(s) for s in sellers)
        ]

    @tool("get_deals")
    def get_deals_tool(product_id: str) -> str:
        """List the public deals (coupon codes) at the shops that sell one product id."""
        sellers = sellers_of(product_id)
        if not sellers:
            return json.dumps(NOT_FOUND)
        rows = benefit_rows(cat().deals, sellers)
        return json.dumps({"type": "deals", "product_id": product_id, "deals": rows})

    @tool("get_shop_benefits")
    def get_shop_benefits_tool(product_id: str) -> str:
        """List the account benefits (such as a student discount or card cashback) at those shops.

        Whether the shopper holds one is decided by compute_total_cost, not here.
        """
        sellers = sellers_of(product_id)
        if not sellers:
            return json.dumps(NOT_FOUND)
        rows = benefit_rows(cat().shop_benefits, sellers)
        return json.dumps({"type": "benefits", "product_id": product_id, "benefits": rows})

    @tool("get_trend")
    def get_trend_tool(id: str) -> str:
        """Read one outside offer by its id: what its source gave. Nothing is computed here."""
        card = trend_card(id)
        if card is None:
            return json.dumps(NOT_FOUND)
        keys = ("id", "title", "amount", "amount_label", "currency", "shop", "found_on", "ends_on", "reasons", "source", "sample")
        return json.dumps({"type": "offer", **{k: card.get(k) for k in keys}})

    @tool("compute_total_cost")
    def compute_total_cost_tool(product_id: str) -> str:
        """Compute the lowest total cost for one product id (the pricing module does the math)."""
        product = cat().product(product_id)
        card = (
            None
            if product is None
            else total_cost_for(cat(), product, profile_store.load(), today_fn(), thresholds)
        )
        return json.dumps(NOT_FOUND if card is None else with_warning(card.to_json()))

    def with_warning(card: dict[str, Any]) -> dict[str, Any]:
        """Add `warning` to a deal card: the stale-price text, or None. Other cards pass through."""
        if card.get("type") == "deal":
            best = card["best"]
            card["warning"] = (
                None
                if card.get("sample")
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
        product = cat().product(product_id)
        asked = product is not None and pending_benefits_question(
            cat(), product, profile_store.load()
        )
        hit = None if asked else cache.cached_deal(key_of(product_id), now_fn(), fresh_hours)
        if hit is None:
            return json.dumps({"type": "cache_miss", "product_id": product_id})
        card = {**hit.card, "cached": True, "cached_at": stamp(hit.saved_at)}
        return json.dumps(with_warning(card))

    @tool("save_deal")
    def save_deal_tool(product_id: str) -> str:
        """Keep the best deal for one product id for later questions (call after compute_total_cost)."""
        product = cat().product(product_id)
        if product is None:
            return json.dumps(NOT_FOUND)
        card = total_cost_for(cat(), product, profile_store.load(), today_fn(), thresholds)
        if not isinstance(card, DealCard):  # no deal yet (benefits question open): keep nothing
            return json.dumps({"type": "saved", "saved": False, "product_id": product_id})
        cache.save_deal(key_of(product_id), card.to_json(), now_fn())
        cache.record_prices(o.offer for o in cat().offers_for(product_id))
        return json.dumps({"type": "saved", "saved": True, "product_id": product_id})

    @tool("get_price_history")
    def get_price_history_tool(product_id: str) -> str:
        """List the prices seen before for one product id (empty until a deal for it was saved)."""
        if cat().product(product_id) is None:
            return json.dumps(NOT_FOUND)
        points = [
            {"shop": p.shop, "price": format_money(p.price), "found_on": p.found_on.isoformat()}
            for p in cache.price_history(product_id)
        ]
        return json.dumps({"type": "price_history", "product_id": product_id, "points": points})

    editor = SettingsEditor(profile_store, SettingsStore(profile_store.path), catalog, now_fn)

    @tool("update_setting", description=UPDATE_SETTING_HELP.format(settings=describe_settings()))
    def update_setting_tool(
        key: str,
        op: str,
        value: str | int | bool | list[str],
        mode: str,
        reason: str,
        state: Annotated[dict[str, Any], InjectedState],
        quote: str = "",
    ) -> str:
        """Change one Settings item (the description above is the one the model sees)."""
        reason = " ".join(reason.split())[:200]
        try:
            if mode not in ("apply", "suggest"):
                raise SettingError("mode must be apply or suggest")
            if mode == "apply" and said_in_latest_message(quote, state["messages"]):
                return json.dumps(editor.apply(key, op, value, reason, "agent"))
            card = editor.suggest(key, op, value, reason)
        except SettingError as problem:
            return json.dumps({"type": "tool_invalid", "message": str(problem)})
        if mode == "apply":  # the code, not the prompt, decides: no matching quote, no write
            card["note"] = "Not applied: the shopper did not say this in their latest message. It is a suggestion."
        return json.dumps(card)

    memory = memory_store or MemoryStore(profile_store.path)

    @tool("recall")
    def recall_tool(scope: str = "", subject: str = "") -> str:
        """List what is remembered about the shopper. `scope` is profile, category or product
        (empty for all); `subject` is the category or product id."""
        items = memory.recall(scope or None, subject or None)
        rows = [
            {"id": m.id, "scope": m.scope, "subject": m.subject, "text": m.text,
             "confidence": m.confidence}
            for m in items
        ]
        return json.dumps({"type": "memories", "items": rows})

    @tool("remember")
    def remember_tool(
        scope: str, text: str, confidence: float, config: RunnableConfig, subject: str = ""
    ) -> str:
        """Remember one short fact about the shopper for later conversations. `scope`: profile
        (brands to avoid, benefits held), category (metrics that matter for it) or product (the
        short list or choice); `subject` is the category or product id (empty for profile);
        `confidence` is 0 to 1: how sure you are the shopper meant it."""
        resolved = resolve_subject(cat(), scope, subject) if scope in SCOPES else subject
        if resolved is None:
            return json.dumps({"type": "error", "message": f"subject {subject!r} is not in the catalog"})
        subject = resolved
        try:
            if not 0.0 <= confidence <= 1.0:
                raise ValueError(f"confidence must be 0..1, got {confidence}")
            # A resume runs this tool again from the top: the level of the turn that asked is
            # passed back in `configurable`, so changing the level meanwhile cannot drop the answer.
            level = config.get("configurable", {}).get("assumption_level")
            if level is None:
                level = profile_store.load().assumption_level
            if should_ask(confidence, level):
                # Too unsure for the shopper's level: one quick question, nothing is written.
                question = {**memory_question(cat(), scope, subject, text, confidence), "level": level}
                chosen = interrupt(question)
                if chosen not in ("profile", "category", "product"):
                    return json.dumps({"type": "skipped"})
                scope, subject = rescope(cat(), scope, subject, chosen)
            saved = memory.remember(scope, text, confidence, now_fn(), subject)
        except ValueError as problem:
            return json.dumps({"type": "error", "message": str(problem)})
        if saved.scope == "profile":  # the one-time profile question is now answered
            profile_store.update(lambda current: replace(current, profile_facts_asked=True))
        return json.dumps({"type": "remembered", "id": saved.id, "scope": saved.scope})

    @tool("move_memory")
    def move_memory_tool(memory_id: int, scope: str, subject: str = "") -> str:
        """Correct a remembered fact: the shopper says it belongs at another scope (profile,
        category or product). Use the id from recall; `subject` is the category or product id."""
        resolved = resolve_subject(cat(), scope, subject) if scope in SCOPES else None
        if resolved is None:
            return json.dumps({"type": "error", "message": f"cannot move to {scope} {subject!r}"})
        moved = memory.move(memory_id, scope, resolved)
        if moved is None:
            return json.dumps(NOT_FOUND)
        return json.dumps({"type": "remembered", "id": moved.id, "scope": moved.scope})

    everything = [
        update_setting_tool,
        move_memory_tool,
        recall_tool,
        remember_tool,
        get_cached_deal_tool,
        save_deal_tool,
        get_price_history_tool,
        get_product_tool,
        get_offers_tool,
        get_deals_tool,
        get_shop_benefits_tool,
        get_trend_tool,
        compute_total_cost_tool,
        deal_search_tool,
        search_products_tool,
    ]
    return [t for t in everything if tools_enabled.get(t.name, True)]
