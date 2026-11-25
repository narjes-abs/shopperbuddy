# 06: Cached deals and stale prices

**What to build:** Repeat questions about the same product reuse a fresh cached deal, price history is kept, and the shopper is warned when a price or deal is stale.

**Blocked by:** 05

**Status:** done (tests/test_deal_cache.py)

- [ ] Tools `get_price_history`, `get_cached_deal` and `save_deal` are used
- [ ] Cache freshness window set in config
- [ ] Fresh cached deal is reused and says when it was found
- [ ] Stale prices or deals carry a visible warning
- [ ] API-seam tests cover fresh cache, expired cache and stale price
