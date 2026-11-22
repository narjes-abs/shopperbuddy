# 12b: Trend cards API over the catalog

**What to build:** `GET /trends` returns the trend cards the picker of UX 12a chose from the sample catalog, for the current profile, built per request. Each card's amount is the product's real total cost from the pricing module.

**Blocked by:** 09, 12a

**Status:** ready-for-agent

**Door:** API change (new endpoint `GET /trends`): a one-way-door class in `.claude/rules/flow-project.md`, stop for the owner's yes. Nothing is stored (stored sets come in UX 16). Blast radius: this branch; the Streamlit client is the only API client. Undo: remove the endpoint and the adapter.

**Spec:** stories 26, 27, 28, 29; Data Shapes, "Trend card"; Trending Strategy, "Sources" (sample catalog row) and "Gate, score and limits" (the worked example); caching table, "One card". Second half of UX 12 in the Ticket Map.

## Rules

- Catalog adapter in `src/shopperbuddy/trends.py`: one candidate per product with offers, from the deal of `deals.py` for the current profile with the question step skipped (as UX 09 does): `amount` the best total, `shop` the best shop, `found_on` the best offer's date, `reference` the next shop's total (`next_shop`), `featured` true when a breakdown step has the `benefit_id` of a public deal, `trust` 1.0, `category` the product category, `live` false, `sample` true.
- Reasons, in this order: `saving` (`amount`, `against` "next_shop"); `deal` (name) for a public deal in the total; `your_benefit` (name) for a held shop benefit in the total. No `ends` reason: the sample deal has no end date.
- Card fields as in spec.md, Data Shapes, "Trend card": `id` "sample:<product id>", `kind` "product", `title` the product name, `summary` null, `picture` `{icon, tint, image: null}`, `amount_label` "total_cost", `currency`, `ends_on` null, `expires_at` the build time plus 24 hours, `target` `{"kind": "product", "id": <product id>}`, `source` `{"id": "sample", "name": "Sample catalog", "url": null, "fetched_at": null}`.
- `GET /trends` returns `{"cards": [...], "source": "sample", "built_at": <now>, "stale": false}`. The time comes from an injected clock: `create_app` gains `now_fn` (default the current UTC time) next to UX 09's `today_fn`.
- Fetching nothing: this endpoint never touches the network.
- `README.md`: one row in the API table. `GLOSSARY.md`: add **Trend set** and **Trend source**.

## Existing tests this changes

None expected.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API (seam 1): on a fresh profile, `GET /trends` returns ids in order `sample:sennheiser-momentum-4`, `sample:sony-wh1000xm5`, `sample:lenovo-yoga-slim-7`, with `source` "sample" and `stale` false.
- [ ] API (seam 1): those cards carry amount and shop 238.99 AudioHub, 268.99 AudioHub, 899.00 CityElectro; saving reasons 30.01, 21.00, 30.00 against "next_shop"; the first two also carry reason `deal` "BLACKWEEK".
- [ ] API (seam 1): no card for Bose QC Ultra, MacBook Air 13 M3 or any running shoe.
- [ ] API (seam 1): with `soundshop-student` held, ids are Sennheiser, `sample:bose-qc-ultra`, Lenovo; Bose shows 239.00 at SoundShop, saving 39.99 and reason `your_benefit` "Student discount"; no Sony card.
- [ ] API (seam 1): with `max_per_category = 1` in the settings, the cards are Sennheiser and Lenovo, fresh and with the student discount.
- [ ] API (seam 1), invariant: for every card, `amount` equals `deal.best.total_cost` of `GET /products/{target.id}` for the same profile.
- [ ] API (seam 5): with a fixed clock, `built_at` equals it and every `expires_at` is 24 hours later.
- [ ] API (seam 1): every card has `sample` true, `amount_label` "total_cost" and `summary` null.

## Look at by eye (evidence, not acceptance)

None: no screen changes (UX 13 draws the cards).

## Size

About 200 changed lines.
