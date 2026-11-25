# 07: Discovery

**What to build:** A shopper names a need in plain words and gets a short list of good products, judged by default metrics and dynamic metrics for that category, each with a one-line reason, and can move straight into Deal search for a chosen product.

**Blocked by:** 04

**Status:** done (tests/test_discovery_followups.py)

- [ ] Default metrics list lives in config
- [ ] Tool `search_products` is used
- [ ] Agent proposes dynamic metrics for the category
- [ ] Short list with one-line reasons per product
- [ ] Shopper can add or drop a metric mid-conversation
- [ ] Honest reply when nothing matches
- [ ] Choosing a product hands off to Deal search without repeating details
- [ ] API-seam tests cover match, no match and hand-off
