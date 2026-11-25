# 05: Deal search: deals and benefits

**What to build:** Deal search also finds deals and shop benefits, counts only the account benefits the shopper holds, combines them under stacking rules and recommends the lowest total cost, with a runner-up when it is close.

**Blocked by:** 04

**Status:** done (tests/test_flow_api.py)

- [ ] Seed data adds deals, shop benefits and benefit rules with stacking rules
- [ ] A seeded shopper profile lists held benefits
- [ ] Tools `get_deals` and `get_shop_benefits` are used
- [ ] Flow runs: availability and prices, deals, benefits, combine and rank, answer
- [ ] Unconfirmed stacking is shown to the shopper
- [ ] Runner-up shown when within a configured margin
- [ ] API-seam tests cover held vs not-held benefits and clashing coupons
