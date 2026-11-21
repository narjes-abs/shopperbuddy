# 02: Pricing module

**What to build:** Given offers, deals, shop benefits, the shopper's held account benefits and stacking rules, the assistant can compute the total cost of each way to buy a product and rank them, with a step-by-step breakdown. No LLM arithmetic (ADR 0002).

**Blocked by:** None (can start immediately)

**Status:** done

- [x] Total cost includes price, shipping, coupons, cashback and points
- [x] Stacking rules are applied as data; disallowed combinations are never produced
- [x] Unknown stacking rule yields the safe best case and an "unconfirmed stacking" flag
- [x] Benefits the shopper does not hold are ignored
- [x] Breakdown lists each item applied, in order
- [x] Tested directly: single offer, shipping, one coupon, coupon plus cashback, two coupons, points, unknown rule, ties

## Comments

**2026-11-21, implemented** in `src/shopperbuddy/pricing.py` (`rank_ways_to_buy`), tests in `tests/test_pricing.py` (12 cases).

Rules pinned by tests:
- Order applied: price, coupons, shipping, cashback, points. Cashback and points use the price after coupons, without shipping.
- Savings round down to the cent; points are whole points. A coupon never takes the price below zero.
- Stacking: a pair is allowed only if both rules list each other. A missing rule is unknown; a known refusal beats an unknown.
- Unknown rule: the total is the best combination that relies on no unknown pair; `unconfirmed_stacking` is set only when an unconfirmed combination would be cheaper.
- Deals count for everyone; shop benefits count only if held. A benefit with no shop applies at every shop.
- Ties: more recently found offer first, then shop name.

Left for later tickets:
- Stale offers and dates on benefits and breakdown steps (ticket 06, story 32): `Benefit` has no date yet.
- Benefits scoped to one product (no `product_id` on `Benefit` yet) and members-only deals that need holding (tickets 04 and 05).
