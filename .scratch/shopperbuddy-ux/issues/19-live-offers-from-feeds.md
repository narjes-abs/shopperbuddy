# 19: Live offers from feeds

**What to build:** A feed adapter turns an RSS or Atom feed with structured product fields into trend candidates. Code reads the price and the reference price from those fields, checks them, and the pricing module computes the saving. Candidates go through the gate and the score of UX 12a. When at least one live card passes, the trend set holds live cards only. `GET /trends/{id}` returns one card.

**Blocked by:** 16 (stored sets and the refresh), 17a and 17b (polite fetcher and cache), 18 (the real sources and which fields they expose).

**Status:** ready-for-agent. Open Question 1 was decided on 2026-11-22 (`decisions.md`); the feeds come from UX 18.

**Door:** API change (new endpoint `GET /trends/{id}`; `GET /trends` can now answer `"source": "live"`) and schema (table `prices_seen` in the app SQLite file). Both are one-way-door classes in `.claude/rules/flow-project.md`: stop for the owner's yes. Blast radius: this branch; the only API client is the Streamlit client; `data/` is local and git-ignored. Undo: remove the endpoint and the feed adapter, drop the table; the sample set comes back.

**Spec:** stories 28, 31, 32, 33, 34, 35, 48; Data Shapes, "Trend card"; Trending Strategy, "Sources", "Numbers from outside sources", "Gate, score and limits", "Caching and limits" (rows "Feed read", "One card", "Price seen"); API additions. **Links:** MVP 10 (feed text is untrusted data), ADR 0002.

## Decided 2026-11-22

The feeds come from UX 18, with the probe's record of the product fields each one carries. The field map below is written for the common RSS product fields (`g:` namespace) and is extended to what those feeds really use. Fixtures copy the field layout the probe reported, with invented values on example.com hosts; nothing from a real site is committed. This ticket starts only once a source has passed UX 18's Door. If UX 18 ends with no feed that carries structured prices, this ticket stops and reports.

## Rules

- Files: new `src/shopperbuddy/trend_feeds.py` (the adapter; place it beside the UX 12b source adapters if they live in a package), `src/shopperbuddy/pricing.py` (saving against a reference price), the trend picker of UX 12a and the store of UX 16 (live set, `prices_seen`), `src/shopperbuddy/api.py` (`GET /trends/{id}`), `README.md` (API table row).
- Seams: seam 6 (the fetcher gets `httpx.MockTransport`; feed fixtures under `tests/fixtures/feeds/`, invented values on example.com hosts), seam 2 (the saving in the pricing module), seam 4 (the picker), seam 5 (the clock for `expires_at` and "ends tomorrow"), seam 1 (the endpoints).
- Tests: new `tests/test_trend_feeds.py`; additions to the UX 12a, UX 12b and UX 16 test files and `tests/test_pricing.py`.
- Parsing: stdlib XML only, no new dependency. A body holding `<!DOCTYPE` or `<!ENTITY` is refused before parsing. At most the 40 newest items per feed and 10 feeds per run.
- Field map (proposed, checked against UX 18): offer price `g:sale_price`, reference `g:price` (the shop's list price), currency from the price field, `g:availability`, end date from `g:sale_price_effective_date`, delivery from `g:shipping` price, product code `g:gtin` or `g:mpn`, category text `g:product_type`. Only these fields give numbers; the title and description never do.
- A candidate is dropped, with its reason in the run report, when: no verified amount (not positive, not the shopper's currency, out of stock); ended; no reference price (reason `no_reference_price`); saving under both `min_saving_amount` (10.00) and `min_saving_share` (5 %); not in a household category from the config list, or adult, gambling or financial-risk content; a duplicate (same product code, or same shop and title: the more trusted, then the cheaper, stays); score under the floor 0.30. Reason names other than `no_reference_price` are proposed.
- The saving is reference minus offer price, computed in the pricing module; the share is measured against the reference. The model never sees, reads or writes a number.
- `amount_label` is `offer_price` unless the delivery cost is known; then the pricing module makes a total cost and the label is `total_cost`.
- A feed with its own price fields has trust 0.6; `featured` is 1 for an item from a deal feed. Trust comes from the source entry.
- `expires_at` is the earlier of the end date and the build time plus 24 hours. A card past it is never served, even stale or offline.
- One kind per set: one passing live card makes the set live (`"source": "live"`, every card `"sample": false`, `kind` `offer`, `target.kind` `trend`). Otherwise the sample set, as in UX 12b.
- `prices_seen`: one row per item per day, kept 90 days, written by the refresh. Nothing reads it yet (it feeds `lowest_seen` later).
- `GET /trends/{id}` (shape proposed, not in spec): `{"card": <trend card>}`; 404 for an id in no kept set; 410 for a card past its `expires_at`.
- Feed text (titles, descriptions) is data. It is cleaned (tags removed, white space collapsed, at most 80 characters for the title) and never placed in a prompt in this ticket.

## Existing tests this changes

None on `feat/grumbles`. The UX 12a, UX 12b and UX 16 tests stay green: with no live source configured the set is the sample set, unchanged.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (pricing): list price 299.00 and sale price 249.00 give a saving of 50.00.
- [ ] Unit (picker): a deal-feed item with its own fields, list price 299.00, sale price 249.00, trust 0.6, gives a card with saving 50.00 and score 0.45.
- [ ] Unit (picker): the same item with sale price 279.00 gives saving 20.00, score 0.25, and no card; ending tomorrow (fake clock) it scores 0.40 and is a card.
- [ ] Unit (adapter): an item with a price and no reference price gives no card and the run report reason `no_reference_price`.
- [ ] Unit (adapter): an item in another currency, an out-of-stock item and an ended item each give no card, with a reason in the run report.
- [ ] Unit (adapter): a body with `<!ENTITY` is refused and the source is skipped for the run; no exception leaves the refresh.
- [ ] Unit (adapter): a feed of 50 items gives at most 40 candidates.
- [ ] Unit (adapter): two items with the same product code from a 0.6 and a 0.8 source keep the 0.8 one.
- [ ] API: with the recorded feed served by `MockTransport` and a refresh run, `GET /trends` answers `"source": "live"` and every card has `"sample": false`.
- [ ] API: with a feed whose items all fail the gate, `GET /trends` answers `"source": "sample"` with the sample cards of UX 12b (`sample:sennheiser-momentum-4` first on a fresh profile).
- [ ] API: `GET /trends/{id}` returns the card for a live id; an unknown id answers 404; the same id after its `expires_at` (fake clock) answers 410.
- [ ] API: after a refresh, `prices_seen` holds one row per live item for that day; a second refresh the same day adds none.
- [ ] No test opens a network connection (the fetcher's transport is always a `MockTransport`).

## Look at by eye (evidence, not acceptance)

- Home at 420 px width, light and dark, with a live set: no "Sample data" mark on the section title, every card shows its shop and date, labels read "price, delivery not included" where delivery is unknown.
- A long feed title cuts cleanly on a two-column card.

## Size

About 380 changed lines. Split line if it grows: the adapter, the saving and the gate for outside offers | the live set, `prices_seen` and `GET /trends/{id}`.
