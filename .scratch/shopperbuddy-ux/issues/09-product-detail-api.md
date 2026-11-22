# 09: Product detail API

**What to build:** `GET /products/{id}` returns everything the product page needs about one catalog product for today's profile: the deal card as built, every shop with its total, every discount or deal that applies with whether the shopper holds it and whether it was applied, and a list of suggested questions (empty until UX 11). Every number comes from the pricing module.

**Blocked by:** None. Base for every ticket here: `feat/grumbles` landed.

**Status:** ready-for-agent

**Door:** API change (new endpoint `GET /products/{id}`): a one-way-door class in `.claude/rules/flow-project.md`, stop for the owner's yes. Read only; nothing is stored, no table. Blast radius: this branch; no client calls it until UX 10. Undo: remove the endpoint.

**Spec:** stories 20, 21, 22, 24; Data Shapes, "Product page"; caching table, "Product page"; Implementation Decisions, "Product detail". **Links:** UX 10 draws the page; UX 11 fills `prompts`; UX 12a reuses the benefit id on breakdown steps.

## Rules

- New function in `src/shopperbuddy/deals.py`: `product_detail(catalog, product_id, profile, today, thresholds) -> ProductDetail | None`, with `ProductDetail.to_json()` in `src/shopperbuddy/cards.py`. None for an unknown id.
- Totals come from `pricing.rank_ways_to_buy` for the current profile. The question step of `deal_search` is skipped: the page always shows totals (reuse `_build_deal`).
- Response, exactly the spec's shape:
  - `product`: `{id, name, category, icon, tint}`.
  - `deal`: the deal card as built (`type` "deal", `sample` true).
  - `offers`: one row per shop, cheapest total first (the ranking's order): `shop`, `url`, `price` and `shipping` (the catalog offer's), `total_cost` (the priced option's), `arrives_on` (today plus the offer's delivery days), `found_on`, `is_best` (true on the first row only).
  - `benefits`: every catalog deal and every shop benefit whose shop is None or sells this product. `kind` "deal" for a catalog deal, "shop_benefit" for a shop benefit. `held`: null for a deal, else whether the profile holds it. `applied`: whether the best row's total uses it.
  - `prompts`: `[]`.
- `applied` is read from data, not from breakdown text: `pricing.BreakdownStep` gains `benefit_id: str | None = field(default=None, compare=False)`, set for each benefit step. `compare=False` keeps the tuple comparisons in `tests/test_pricing.py` (six `best.breakdown == (...)` checks) and `tests/test_deals.py` green. The deal card's JSON does not change shape (the field is not written into `breakdown`).
- `create_app` gains `today_fn: Callable[[], date] = date.today`, used by the tools and by this endpoint (today `date.today` is hard-coded in the lifespan), so tests can fix the day.
- Path id pattern `^[a-z0-9-]{1,64}$`: an id that does not fit answers 422; a fitting id not in the catalog answers 404.
- Money is a string with two decimals; dates are ISO strings.
- `README.md`: one row in the API table.
- `GLOSSARY.md`: add **Product page**.

## Existing tests this changes

None. `BreakdownStep` gains a field with a default that takes no part in equality, so the `BreakdownStep(...)` tuples in `tests/test_pricing.py` and `tests/test_deals.py` stay green; the deal card JSON is unchanged. Tests go in `tests/test_api.py` (seam 1) and `tests/test_pricing.py` (seam 2).

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API, fresh profile, `GET /products/sony-wh1000xm5`: `offers` has 4 rows with `shop` and `total_cost` in order AudioHub 268.99, TechMarkt 289.99, SoundShop 299.00, CityElectro 309.00; only the first has `is_best` true.
- [ ] API, same call: the AudioHub row has `price` "279.00" and `shipping` "4.99"; `deal.best.total_cost` equals `offers[0].total_cost`; `deal.breakdown` is Price at AudioHub 279.00, Coupon BLACKWEEK −15.00, Shipping 4.99.
- [ ] API, same call: `benefits` holds BLACKWEEK with `kind` "deal", `shop` "AudioHub", `held` null, `applied` true, and Student discount with `kind` "shop_benefit", `shop` "SoundShop", `held` false, `applied` false.
- [ ] API, with `soundshop-student` held: `offers[0]` is SoundShop 259.00 and `offers[1]` AudioHub 268.99; Student discount has `held` true and `applied` true; BLACKWEEK has `applied` false.
- [ ] API: with a fixed `today_fn`, each row's `arrives_on` equals that day plus the offer's delivery days in the catalog.
- [ ] API: `prompts` is `[]`; `product` is `{id, name, category, icon, tint}` with `id` "sony-wh1000xm5".
- [ ] API: `GET /products/not-a-product` answers 404; `GET /products/Bad.Id` answers 422.
- [ ] API: a product whose profile is fresh and `benefits_answered` false still gets a deal (no question card).
- [ ] Unit: on a small hand-built catalog where a shop benefit belongs to a shop that does not sell the product, that benefit is absent from `benefits`.
- [ ] Unit: `rank_ways_to_buy` marks the coupon step of the Sony AudioHub option with `benefit_id` "audiohub-blackweek" and the price and shipping steps with None.

## Look at by eye (evidence, not acceptance)

- No screen changes.

## Size

About 230 changed lines.
