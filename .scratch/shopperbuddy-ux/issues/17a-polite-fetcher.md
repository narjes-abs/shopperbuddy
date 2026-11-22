# 17a: Polite fetcher

**What to build:** The only code that touches an outside site. It holds every fetching rule of the spec in code: the owner's terms flag per source, `robots.txt`, public pages only, allowed redirect hosts, one request per 2 seconds per host, a generic user agent, size, time and count limits, and leaving a site alone after 403 or 429. Nothing calls it on a page load. The source list lives in the config file. This ticket also makes the document changes for live trend sources.

**Blocked by:** None

Note: the `intent.md` change below was done in F0 (2026-11-22); only the ADR remains here.

**Status:** ready-for-agent

**Door:** Outside requests (new code that can send requests to outside sites) and two document changes (`intent.md`, a new ADR). Both stop for the owner's yes. No test and no default run sends a request: the shipped config lists no source, and the refresh of UX 16 does not call the fetcher until UX 19. Blast radius: this branch; no table. Undo: remove `fetching.py` and the `[[trends.sources]]` parsing; revert the two documents.

**Spec:** stories 47, 50; Trending Strategy, "Sources", "Rules for fetching" and "Caching and limits" (row "Page read"); Implementation Decisions, "Polite fetcher"; Testing Decisions, seam 6; Config additions; Documents to change (the three UX 17 rows). UX 17 of the Ticket Map is cut in two to stay under 400 lines: this part (the rules per run and the documents) and UX 17b (the cache, source health and the probe command).

## Rules

- New module `src/shopperbuddy/fetching.py`, class `PoliteFetcher(settings, transport, clock, sleep)`. It is the only module in `src/` that imports `httpx`. Tests pass `httpx.MockTransport`; `clock` and `sleep` are injected so the rate limit is tested without waiting.
- One fetcher lives for one run. `fetch(source, url) -> FetchResult` returns the body or a skip reason (`terms_not_ok`, `robots_disallow`, `robots_unreadable`, `not_https`, `redirect_host`, `too_many_redirects`, `too_large`, `timeout`, `host_blocked`, `run_limit`, `http_<status>`).
- Rules, in order, each in code:
  1. A source is fetched only when its config says `terms_ok = true`.
  2. `robots.txt` is read once per host per run (through the same transport) and obeyed for the configured user agent. A 404 means allowed; any other failure skips the host for the run.
  3. Only `https` URLs, only GET, no login, no cookies (a `Set-Cookie` is dropped; no request carries a `Cookie` header), no forms. Redirects are followed by hand, at most 3, and only to `https` hosts on the source's `link_hosts` list.
  4. At most one request per 2 seconds per host (`min_interval_s`). The `User-Agent` header is `[trends] user_agent` from the config file; no personal data in any request (no name, no email, no path from the developer's machine).
  5. A 403 or 429 from a host leaves that host alone for the rest of the run: later fetches to it return `host_blocked` without a request.
  6. Limits per request and run: body at most 1 MB (`max_body_bytes`; a larger body is cut off and returns `too_large`), 10 seconds (`timeout_s`), 60 fetches per run (`max_fetches_per_run`, then `run_limit`).
- Config, `Settings.trends`: `user_agent` (default "ShopperBuddy/0.1 (+https://example.com/shopperbuddy)"), `min_interval_s` 2, `timeout_s` 10, `max_body_bytes` 1048576, `max_fetches_per_run` 60. `[[trends.sources]]` entries: `id`, `kind` (`feed` or `page`), `url`, `country`, `trust`, `terms_ok` (default false), `images_ok` (default false), `link_hosts` (list). The shipped config file lists no source; UX 18 adds the owner's.
- Fetching happens in a refresh run, never on a request: no API route imports `fetching`.
- Documents (on the owner's yes; the owner allowed live trend fetching on 2026-11-22):
  - `intent.md`, section 9, "Out of scope for now": "live scraping" goes for trend sources; the line keeps "public pages only, no logins, each site's terms and robots.txt".
  - `intent.md`, section 9, "Later: live data sources": feeds and pages with structured data are in scope; Crawl4AI and Bright Data stay later.
  - A new ADR "Live trend sources", number 0005 (UX 07 adds 0004): extends ADR 0002 to outside numbers: read by code from structured fields, shown with source and date, arithmetic in pricing code, never extracted or written by the model. It records the fetching rules above.
- `README.md`: "Live trend sources" (the rules in one list, and that the owner sets `terms_ok` after reading each site's terms). `GLOSSARY.md`: nothing new (Trend source comes with UX 12b).

## Existing tests this changes

None expected. Every new `Settings` field has a default, so the hand-built `Settings` in `tests/conftest.py` and `tests/test_api.py` keep working.

## Acceptance

Each line is a test or a command. Every test uses `httpx.MockTransport` (seam 6); none touches the network.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (seam 6): a source with `terms_ok` false returns `terms_not_ok` and the transport sees no request.
- [ ] Unit (seam 6): `robots.txt` with `Disallow: /deals` returns `robots_disallow` for `/deals/x` and fetches `/other`; `robots.txt` answering 404 allows; answering 500 returns `robots_unreadable` for every URL on that host; `robots.txt` is requested once per host per run.
- [ ] Unit (seam 6): an `http://` URL returns `not_https` without a request.
- [ ] Unit (seam 6): a redirect to a host on `link_hosts` is followed; to another host returns `redirect_host`; a fourth redirect returns `too_many_redirects`.
- [ ] Unit (seam 6): after a response with `Set-Cookie`, the next request to that host has no `Cookie` header; every request's method is GET and its `User-Agent` equals the configured one.
- [ ] Unit (seam 5, 6): two fetches to one host with a fake clock call `sleep` with 2 seconds before the second; fetches to two hosts do not wait.
- [ ] Unit (seam 6): after a 429 (and, in a second test, a 403) from a host, the next fetch to that host returns `host_blocked` and the transport sees no request.
- [ ] Unit (seam 6): a body of 1048577 bytes returns `too_large`; the 61st fetch in one run returns `run_limit`.
- [ ] Unit: `Settings` without `[trends]` has the defaults above and an empty source list; a source without `terms_ok` loads with `terms_ok` false.
- [ ] `grep -rlE "import httpx|from httpx" src/shopperbuddy` lists only `fetching.py`; `grep -n "fetching" src/shopperbuddy/api.py` finds nothing.
- [ ] `grep -n "live scraping" intent.md` no longer finds it in "Out of scope for now"; `ls docs/adr` shows the new ADR "Live trend sources".

## Look at by eye (evidence, not acceptance)

None: no screen changes. Read the new ADR next to ADR 0002 for overlap.

## Size

About 370 changed lines, documents included. Split line if it grows: the rules 1 to 4 and the config | rules 5 and 6 and the documents.
