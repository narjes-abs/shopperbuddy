# 20: Live offers from pages

**What to build:** A page adapter reads a schema.org offer from a shop's or provider's page and turns it into a trend candidate. A deal-feed item is followed to its shop page, and the price on that page replaces the feed's own, so the card's price was read where it is sold.

**Blocked by:** 19

**Status:** ready-for-agent. Open Question 1 was decided on 2026-11-22 (`decisions.md`); the pages come from UX 18.

**Door:** none new. The endpoints and the schema of UX 19 are unchanged; the outside requests stay inside the source list and allowed link hosts the owner approved in UX 18.

**Spec:** stories 31, 32, 36; Trending Strategy, "Sources" (trust 1.0 and 0.8), "Rules for fetching" (rule 3, redirects), "Numbers from outside sources", "Caching and limits" (row "Page read"). **Links:** MVP 10, ADR 0002.

## Decided 2026-11-22

The page sources and the allowed link hosts come from UX 18. Fixtures copy the layout the probe reported, with invented values on example.com hosts; nothing from a real site is committed. This ticket starts only once a source has passed UX 18's Door. If UX 18 ends with no page that carries schema.org offers, this ticket stops and reports.

## Rules

- Files: new `src/shopperbuddy/trend_pages.py` (beside `trend_feeds.py`), `src/shopperbuddy/trend_feeds.py` (follow the item link), `README.md` ("Live trend sources": page sources).
- Seams: seam 6 (`httpx.MockTransport`, page fixtures under `tests/fixtures/pages/`, invented values on example.com hosts), seam 2 (saving), seam 4 (picker).
- Tests: new `tests/test_trend_pages.py`; additions to `tests/test_trend_feeds.py`.
- Parsing: stdlib `html.parser` collects `<script type="application/ld+json">` blocks; each is read with `json.loads`. Microdata and RDFa are left out (proposed; extend if UX 18's pages need them). No new dependency.
- From a `Product` with `offers` (an `Offer` or the first `Offer` of an `AggregateOffer` in the shopper's currency): price `price`, currency `priceCurrency`, availability `availability` (must be `InStock`), end date `priceValidUntil`, list price from a `priceSpecification` whose `priceType` is `ListPrice` or `StrikethroughPrice`, delivery from `shippingDetails` rate, product code from `gtin*` or `mpn`, picture URL from `image` (used only by UX 23).
- A page with a price and no list price gives no card (reason `no_reference_price`).
- Trust: 1.0 for a page source; 0.8 for a deal-feed item whose price was read on its shop page. The feed's own price is not used for that card.
- A feed item link is followed only when its host is on the source's allowed link hosts; a redirect only to such a host; at most 3 redirects. Limits from the fetcher: 60 page fetches per run, 1 MB per body, 10 seconds. A page that cannot be read drops that candidate, with its reason in the run report.
- Fetching happens only in the refresh, never when a page of the app loads.

## Existing tests this changes

None. The UX 19 tests stay green.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (adapter and picker): a shop's page with price 59.00 and list price 79.00, trust 1.0, gives a card with score 0.60.
- [ ] Unit: a deal-feed item whose shop page gives 59.00 and list price 79.00, trust 0.8, gives a card with score 0.60, and its amount is the page's 59.00, not the feed's.
- [ ] Unit: a page with a price and no list price gives no card and the reason `no_reference_price`.
- [ ] Unit: a page whose `availability` is `OutOfStock` gives no card.
- [ ] Unit: a feed item linking to a host not on the allowed list is not fetched (the `MockTransport` records no request to it) and gives no card.
- [ ] Unit: a redirect to a host not on the list is not followed; a fourth redirect is not followed.
- [ ] Unit: a body over 1 MB drops the candidate; the refresh goes on.
- [ ] Unit: a run with 70 page links makes at most 60 page requests.
- [ ] Unit: a page with two JSON-LD blocks, one broken, still reads the valid one.

## Look at by eye (evidence, not acceptance)

No screen changes beyond UX 19. Read the run report of a hand refresh against the real sources: every dropped page names its reason.

## Size

About 260 changed lines.
