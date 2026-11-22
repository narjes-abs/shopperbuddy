# 16: Trend store and refresh

**What to build:** Trend sets are built by a refresh, stored in the app SQLite file and served at once. Home always gets the last good set; a refresh by timer or by command replaces it when done. A set that is too old is marked stale, a card past its `expires_at` is never served, and each refresh leaves a report of what it kept and dropped.

**Blocked by:** 12b

**Status:** ready-for-agent

**Door:** Schema (new table `trend_sets` in the app SQLite file): a one-way-door class in `.claude/rules/flow-project.md`, stop for the owner's yes. Nothing existing is changed or migrated. `GET /trends` keeps its shape. Blast radius: this branch; `data/` is local and git-ignored. Undo: drop the table; `GET /trends` goes back to building per request.

**Spec:** stories 33, 35, 47, 48, 51; Trending Strategy, "Caching and limits" (rows "Trend set", "One card", "Refresh run"); Implementation Decisions, "Trend store and refresh"; Testing Decisions, seam 5; Config additions.

## Rules

- New table `trend_sets`: `id` (primary key), `built_at`, `source` ("sample" or "live"), `profile_key` (the held benefit ids, sorted, and the build date), `cards` (JSON), `report` (JSON). After each insert only the newest 5 rows stay.
- A set keeps up to 24 cards (`keep_per_set`): the picker of UX 12a runs with `max_cards` 24. `GET /trends` serves, from the newest set, the cards whose `expires_at` is after now, then applies `max_cards` (6) and `max_per_category` (2) in the stored order.
- A card past its `expires_at` is never served, also when the set is stale or the refresh is off.
- `stale` is true when the served set's `built_at` is older than `refresh_hours`. The last good set stays when a refresh fails. The sample set is rebuilt on a request whenever it is missing, older than `refresh_hours`, or built for another day or other held discounts, so it is never stale; only a live set can be.
- The sample set is rebuilt when the held discounts or the date change: `GET /trends` compares the newest sample set's `profile_key` with the current one and, when they differ, builds and stores a new sample set before answering. This reads only the catalog and fetches nothing, so it is not a refresh run. Live sets are never built on a request.
- Refresh run (`refresh_once(clock)`): builds a set from the sources it knows (in this ticket only the sample catalog), stores it with its report. One run at a time (a second call while one runs returns "busy" and does nothing); at most 120 seconds (`refresh_timeout_s`), after which the run stops and the last good set stays.
- `[trends] refresh`: `background`, `manual` or `off`. Default in code: `off`. The shipped `config/shopperbuddy.toml` sets `background`. With `background`, the API lifespan starts a task that runs every `refresh_hours` (default 8, allowed 6 to 12, else `ValueError` at load) and once at start when the newest set is older. With `manual` or `off`, no task runs; `manual` still allows the command.
- Command: `uv run python -m shopperbuddy.trends refresh` runs one refresh on the configured app file and prints the report: one line per candidate (`kept` or the drop reason), then one line `kept <n> dropped <m> source <sample|live>`. Exit 0 on success, 1 on failure. It prints no secret and no profile name.
- The store and the refresh take the time as an argument (an injected clock), like `today_fn` in the tools.
- `README.md`: "Trend refresh" (the three modes and the command).

## Existing tests this changes

None expected. The test settings have no `[trends]` table, so `refresh` is `off` and no task starts in `tests/conftest.py`'s API.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API (seam 5): with a fake clock, the first `GET /trends` stores one set; a second call returns the same `built_at`.
- [ ] API (seam 5): after holding `soundshop-student`, the next `GET /trends` returns a new `built_at` and includes `sample:bose-qc-ultra`.
- [ ] API (seam 5): moving the clock to the next day gives a new sample set.
- [ ] Unit (seam 5): with `refresh_hours` 8, a hand-made set marked `live` and built 9 hours before now is served with `stale` true; built 7 hours before, `stale` false. A sample set of the same age is rebuilt and served with `stale` false.
- [ ] Unit (seam 5): a stored card whose `expires_at` is one second before now is not served, also when the refresh is `off`.
- [ ] Unit (seam 5): with 24 stored cards and the first two expired, the served list starts at the third and holds 6.
- [ ] Unit (seam 5): after six refresh runs, the table holds 5 rows.
- [ ] Unit (seam 5): a refresh whose candidate source raises keeps the last set, and that set is served with its old `built_at`.
- [ ] Unit: a second `refresh_once` while one runs returns "busy" and stores nothing.
- [ ] Unit: a refresh that runs longer than `refresh_timeout_s` (set to a fraction of a second, with a slow fake source) stops and stores nothing.
- [ ] Unit: `Settings` without `[trends]` has `refresh` "off" and `refresh_hours` 8; `refresh_hours` 5 or 13 raises `ValueError` naming the key.
- [ ] API (seam 1): with `refresh` "off", the API starts no background task (no refresh run recorded after start-up).
- [ ] Command: `uv run python -m shopperbuddy.trends refresh` on a temporary app file prints a last line that starts with `kept 3 ` and ends with `source sample`, one line per catalog product above it, and exits 0.

## Look at by eye (evidence, not acceptance)

None: no screen changes. Home's "Updated … ago" is UX 13's.

## Size

About 380 changed lines. Split line if it grows: the store, `stale` and expiry, and the sample rebuild | the refresh run, the timer and the command.
