# 18: Real trend sources: evidence, proposal and the owner's yes

**What to build:** An agent finds candidate trend sources for the catalog's country, gathers the evidence for each (robots.txt, what the terms page says, the output of the UX 17b probe) and proposes at most three as `[[trends.sources]]` entries with `terms_ok = false`. The owner turns a source on with one yes at the Door. A config test keeps every entry inside the fetching rules. This ticket is what tells UX 19 to UX 23 which structured fields the real sources expose.

**Blocked by:** 17a, 17b (the polite fetcher, the `[[trends.sources]]` settings and the probe command).

**Status:** ready-for-agent. Open Question 1 was decided on 2026-11-22 (`decisions.md`). The agent stops at the Door: only the owner sets `terms_ok = true`.

**Door:** config (outside requests). Two stops for the owner's yes. First, before any request leaves: the agent lists its candidate sites (name and address only) and waits. Second, once per source: turning it on (`terms_ok = true`) makes the app send requests to that site on every refresh. Blast radius: the refresh of the local API only; nothing is sent but GET requests with the generic user agent from the config file; no personal data in any request. Undo: set `terms_ok = false` on the entry or remove it; the next refresh falls back to the sample set (UX 16).

**Spec:** stories 31, 47, 49; Trending Strategy, "Sources", "Rules for fetching", "What this version does not deliver"; Config additions; Open Questions 1. **Links:** MVP 10 (fetched text is untrusted data).

## Decided 2026-11-22

1. Country and currency: the catalog's (DE, EUR).
2. The agent names no more than 5 candidates and proposes no more than 3. It prefers a shop's or provider's own feed or page over a deal site. It lists the candidates for the owner and waits for a yes before the first request (the first stop at the Door).
3. For each agreed candidate it reads robots.txt first, then the terms page, then runs the probe. Where robots.txt disallows the address, it stops there. It records the link to the terms page, the date, one sentence on what the terms say about automated reading, the robots verdict and the probe's output.
4. A candidate whose terms forbid automated reading, or whose robots.txt disallows the address, is dropped and named in the hand-off.
5. Every entry is written with `terms_ok = false` and `images_ok = false`. The agent never sets either to true. The owner's yes at the Door turns one source on.

## Rules

- Files: `config/shopperbuddy.toml` (the entries), `README.md` (section "Live trend sources": how to add a source, what `terms_ok` and `images_ok` mean, the probe command), `tests/test_config.py` (one new test).
- Seam: the config loader (seam 1 setup) for the test; the probe runs by hand against the network and is never part of `uv run pytest -q`.
- Each entry holds the fields named in Config additions: `id`, `kind`, `url`, `country`, `trust`, `terms_ok`, `images_ok`, allowed link hosts. `trust` comes from the Sources table: 1.0 for a shop's or provider's page, 0.8 for a deal feed whose price is checked on the shop's page, 0.6 for a feed with its own structured price fields.
- Every `url` is `https`. No URL carries a login, a token, a session id or any personal value.
- The probe (`uv run python -m shopperbuddy.fetching probe <url>`, UX 17b) runs once per candidate, after its terms page was read. Its output (robots verdict, status, structured price fields found) is kept in the local task folder `docs/work/<task>/`, not committed, and summarised in one line per source in this ticket's hand-off.
- A source whose probe finds no structured price field is not added: under "no verified price, no card" it can never give a card.
- After the owner's yes for a source, by hand: `uv run python -m shopperbuddy.trends refresh`. Before UX 19 there is no feed or page adapter, so this run gives the sample set; the run report must show that source as fetched and every entry still at `terms_ok = false` as skipped. This proves the fetching rules against a real host.
- The shipped config keeps `trends.refresh` as the shipped value from UX 16; code defaults stay "off".

## Existing tests this changes

None. `test_default_config_file_loads` and `test_default_config_file_has_app_path` must stay green with the new entries.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: every `[[trends.sources]]` entry in the shipped config has an `https` URL, a `kind` the code knows, a `trust` of 1.0, 0.8 or 0.6, a `country` equal to the catalog's country, and `terms_ok` set to true or false explicitly (no entry relies on a default).
- [ ] Unit: no shipped entry's URL holds a query parameter named like a key, token or session (`key`, `token`, `session`, `sid`, `auth`).
- [ ] Unit: every shipped entry has `images_ok` false.
- [ ] Command (by hand, network): `uv run python -m shopperbuddy.fetching probe <url>` for each entry prints a robots verdict of allowed and names at least one structured price field.
- [ ] Command (by hand, network): `uv run python -m shopperbuddy.trends refresh` finishes within 120 seconds and its run report lists every entry by `id`, fetched or skipped with a reason.

## Look at by eye (evidence, not acceptance)

No screen changes. Read the run report of the first live run and check no source was hit more than once per 2 seconds.

## Size

About 80 changed lines (config entries, README section, one test).
