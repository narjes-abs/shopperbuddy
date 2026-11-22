# 12a: Trend picker

**What to build:** A pure function that takes trend candidates and the rules, and returns the trend cards worth a look today: the gate, the score and the limits of the spec, with every number from the pricing module. No endpoint yet; UX 12b serves it.

**Blocked by:** 09 (it adds `benefit_id` to `pricing.BreakdownStep`). Base: `feat/grumbles` landed (`[pricing]` thresholds, `saving` on the deal card).

**Status:** ready-for-agent

**Door:** None. No endpoint, no table, no outside request. `[trends]` is a new config table whose fields all have defaults.

**Spec:** stories 27, 28, 29, 32, 34; Trending Strategy, "Who decides what", "Numbers from outside sources" and "Gate, score and limits"; Testing Decisions, seams 2 and 4; Implementation Decisions, "Trend picker". UX 12 of the Ticket Map is cut in two to stay under 400 lines: this part (the picker) and UX 12b (the catalog adapter and `GET /trends`).

## Rules

- New module `src/shopperbuddy/trends.py` with a pure function `pick(candidates, rules) -> list[TrendCard]`. Inputs in, value out: no I/O, no clock read (a candidate carries its own dates; `today` is an argument).
- A candidate holds the fields of the trend card in spec.md, Data Shapes, "Trend card", plus what the gate needs: `reference` (the amount the saving is measured against and its kind: `next_shop`, `list_price` or `lowest_seen`), `household_category` (outside offers), `blocked_content` (bool), `product_code` (or null), `trust`, `featured` (bool), `live` (bool).
- Pricing (seam 2): "a public deal is part of the total" is read from `BreakdownStep.benefit_id` (added by UX 09), never from text. The saving amount, its share of the reference and the saving part of the score (the larger of share ÷ `big_saving_share` and amount ÷ `big_saving_amount`, capped at 1, with the `[pricing]` thresholds of `feat/grumbles`) are computed in `pricing.py`.
- Gate, all must hold:
  1. An amount above zero in the shopper's currency. A candidate with no reference is dropped with reason `no_reference_price`.
  2. Not ended (`ends_on` is null or not before `today`).
  3. A real saving: at least `min_saving_amount` (10.00) or at least `min_saving_share` (0.05) of the reference.
  4. For outside offers: `household_category` is in the config list, and `blocked_content` is false.
  5. Not a duplicate (same `product_code`, or same shop and title, case-folded): the more trusted stays, then the cheaper.
- Score = trust × (0.60 × saving + 0.25 × time + 0.15 × featured). Time is 1 when it ends within 3 days, 0.5 within 7, else 0. Weights from config. The score parts are strings with two decimals, as in the card's `score`.
- Limits: floor 0.30; at most 6 cards (`max_cards`); at most 2 per category (`max_per_category`; the product category for catalog cards, the household category for outside offers); order by score, then saving amount (larger first), then title.
- One kind per set: when at least one live candidate passes, only live cards are returned; else the sample cards.
- The function also returns a report: one line per candidate with `kept` or the drop reason (`no_reference_price`, `ended`, `small_saving`, `category`, `blocked_content`, `duplicate`, `below_floor`, `category_full`, `over_limit`, `sample_hidden_by_live`). UX 16 stores it.
- `config.py`: `Settings.trends` with defaults in code: `min_saving_amount` "10.00", `min_saving_share` "0.05", weights 0.60 / 0.25 / 0.15, `floor` "0.30", `max_cards` 6, `max_per_category` 2, `household_categories` (empty list in code; the shipped config file lists the owner's). The hand-built `Settings` in `tests/conftest.py` and `tests/test_api.py` keep working unchanged.
- `GLOSSARY.md`: add **Trend card** and **Outside offer**.

## Existing tests this changes

None expected. `tests/test_pricing.py` and `tests/test_deals.py` stay green.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines" and "Gate, score and limits".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (seam 2, `tests/test_pricing.py`): the saving part function in `pricing.py` caps at 1 (a saving at or above `big_saving_amount` gives "1.00") and gives "0.00" for a zero saving.
- [ ] Unit (seam 4): a deal-feed candidate with its own fields, list price 299.00, sale price 249.00, trust 0.6: saving 50.00, score total "0.45", kept.
- [ ] Unit (seam 4): the same with sale price 279.00: saving 20.00, score "0.25", dropped `below_floor`; ending tomorrow: score "0.40", kept.
- [ ] Unit (seam 4): a page candidate with a price and no list price is dropped with `no_reference_price`.
- [ ] Unit (seam 4): a shop page with price 59.00 and list price 79.00, trust 1.0: score "0.60", kept; the same values from a deal feed checked on the shop page, trust 0.8: score "0.60", kept.
- [ ] Unit (seam 4): saving 9.99 on a reference of 268.99 is dropped `small_saving`; saving 10.00 is kept; a saving of exactly 5 % of the reference is kept.
- [ ] Unit (seam 4): a candidate with `ends_on` yesterday is dropped `ended`.
- [ ] Unit (seam 4): an outside offer outside the household list is dropped `category`; one with `blocked_content` is dropped `blocked_content`.
- [ ] Unit (seam 4): two candidates with the same `product_code` keep the more trusted; at equal trust, the cheaper.
- [ ] Unit (seam 4): eight passing candidates in four categories give 6 cards and never 3 of one category; with `max_per_category = 1`, one per category.
- [ ] Unit (seam 4): equal scores order by saving amount, then title.
- [ ] Unit (seam 4): one passing live candidate among passing sample candidates returns only the live card; the sample ones report `sample_hidden_by_live`.
- [ ] Unit (seam 4): every dropped candidate appears in the report with one reason; the report's kept count equals the number of cards.
- [ ] Unit: `Settings` built without a `[trends]` table has the defaults above.

## Look at by eye (evidence, not acceptance)

None: no screen changes.

## Size

About 330 changed lines. Split line if it grows: gate and score | limits, one kind per set and the report.
