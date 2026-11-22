"""Agent tools: thin wrappers over `deals`; every number comes from code (ADR 0002)."""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import date
from decimal import Decimal, InvalidOperation

from langchain_core.tools import BaseTool, tool

from shopperbuddy.catalog import Catalog
from shopperbuddy.deals import deal_search, discover
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import ProfileStore

NOT_FOUND = {"type": "none", "message": "Not in the sample catalog."}


def make_tools(
    catalog: Catalog,
    profile_store: ProfileStore,
    today_fn: Callable[[], date],
    thresholds: SavingThresholds = SavingThresholds(),
) -> list[BaseTool]:
    """The two tools. The profile is read at call time, so changes apply at once."""

    @tool("deal_search")
    def deal_search_tool(product: str) -> str:
        """Find the lowest total cost for one named product."""
        card = deal_search(catalog, product, profile_store.load(), today_fn(), thresholds)
        return json.dumps(NOT_FOUND if card is None else card.to_json())

    @tool("discover")
    def discover_tool(need: str, budget: str | None = None) -> str:
        """Suggest products from the catalog for a need."""
        try:
            limit = Decimal(budget) if budget else None
        except InvalidOperation:
            limit = None  # shortcut: an unreadable budget means no budget, not an error
        card = discover(catalog, need, limit, profile_store.load(), today_fn(), thresholds)
        return json.dumps(NOT_FOUND if card is None else card.to_json())

    return [deal_search_tool, discover_tool]
