# 17b: Fetch cache, source health and the source probe

**What to build:** The polite fetcher of UX 17a keeps what it read: a feed or page body for 6 hours and a `robots.txt` for 24 hours, in the app SQLite file. It counts failures per source, skips a failing source for the run and pauses it after three failed runs until the developer turns it back on. A probe command shows what a possible source exposes before it is added.

**Blocked by:** 17a

**Status:** ready-for-agent

**Door:** Schema (new tables `fetch_cache` and `source_health` in the app SQLite file) and outside requests (the probe command sends at most two requests to an address the developer types). Both are one-way-door classes in `.claude/rules/flow-project.md`: stop for the owner's yes. Nothing existing is changed or migrated. Blast radius: this branch; `data/` is local and git-ignored; the probe runs only by hand. Undo: drop the two tables and the probe command.

**Spec:** stories 47, 48, 49, 50; Trending Strategy, "Rules for fetching" (rule 5, the pause) and "Caching and limits" (rows "Feed read", "Page read", "robots.txt", "Source health"); Testing Decisions, seams 5 and 6. Second half of UX 17 in the Ticket Map.

## Rules

- Table `fetch_cache`: `url` (primary key), `fetched_at`, `status`, `body`. A feed or page body is reused for 6 hours (`body_ttl_hours`), a `robots.txt` for 24 hours (`robots_ttl_hours`). A reused body sends no request and does not count toward `max_fetches_per_run`. Only 200 answers are kept.
- Table `source_health`: `source_id` (primary key), `failed_runs`, `paused` (bool), `last_reason`.
- Within a run, 3 failed fetches from one source skip it for the rest of the run (`source_skipped`).
- A run in which a source ends skipped, or fetches nothing successfully, counts as a failed run for it; a good run sets `failed_runs` to 0. After 3 failed runs in a row, `paused` is true and the fetcher returns `source_paused` without a request.
- The developer turns a source back on with `uv run python -m shopperbuddy.fetching resume <source id>`, which clears `paused` and `failed_runs` and prints one line. An unknown id prints an error and exits 1.
- The fetcher's run report (used by UX 16's report) gains, per source: fetches sent, bodies reused, failures, and `paused` when it is.
- Probe: `uv run python -m shopperbuddy.fetching probe <url>` prints the `robots.txt` verdict for the configured user agent, the HTTP status, and which structured price fields the address exposes: schema.org `Offer` fields in JSON-LD (`price`, `priceCurrency`, `availability`, `priceValidUntil`, and a list price when given) or feed item price fields. It makes at most two requests (`robots.txt` and the address), obeys every rule of UX 17a except `terms_ok` (it exists to help the owner decide), and stores nothing. It prints no secret and no personal data.
- Config, `Settings.trends`: `body_ttl_hours` 6, `robots_ttl_hours` 24, `failures_per_run` 3, `failed_runs_to_pause` 3; all with defaults.
- The cache and health code take the time as an argument (an injected clock).
- `README.md`: "Live trend sources" gains the probe and resume commands.

## Existing tests this changes

None expected. UX 17a's fetcher tests run without a store unless one is given; give the fetcher an optional store so they stay green.

## Acceptance

Each line is a test or a command. Every test uses `httpx.MockTransport` and files recorded under `tests/fixtures/` (seam 6); none touches the network.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (seam 5, 6): a page fetched at 10:00 is served from the cache at 15:59 with no request, and fetched again at 16:01.
- [ ] Unit (seam 5, 6): `robots.txt` read at day 1 10:00 is reused at day 2 09:59 and read again at day 2 10:01.
- [ ] Unit (seam 6): a 500 answer is not cached; a reused body does not count toward the 60 fetches of a run.
- [ ] Unit (seam 6): three failed fetches from one source in one run make the fourth return `source_skipped` without a request.
- [ ] Unit (seam 5, 6): three failed runs in a row set `paused`; the next run returns `source_paused` for that source without a request; a good run in between resets the count.
- [ ] Command: `uv run python -m shopperbuddy.fetching resume <id>` on a paused source clears it (checked in the table); with an unknown id it exits 1.
- [ ] Unit (seam 6): the probe on a recorded page with a JSON-LD `Offer` (`tests/fixtures/probe_offer.html`) reports `price`, `priceCurrency` and `availability`; on a recorded page without one, reports no price fields; the transport sees at most two requests and no table is written.
- [ ] Unit (seam 6): the probe on a host whose `robots.txt` disallows the path reports "disallowed" and does not request the address.

## Look at by eye (evidence, not acceptance)

None: no screen changes. Run the probe once by hand on a public page the owner names, and read its output.

## Size

About 340 changed lines, fixtures included. Split line if it grows: the cache and source health | the probe command.
