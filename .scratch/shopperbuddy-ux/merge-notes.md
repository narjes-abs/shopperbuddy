# Merge notes for the spec author (from helpers)

## Helper C (UX 18 to 26)
1. UX 21 is about 420 lines. It is split inside its file into Part A (page, ~190) and Part B (API, ~230). Decide whether these become two files.
2. UX 18 "first live run" can't give live cards before UX 19 and 20 exist. Limited to "fetching works" plus a run report.
3. UX 22 Door says none, but the words cache needs a table. Is that schema?
4. Content rule 8 (no digits in model text) clashes with product names like "WH-1000XM5". Proposed: fall back to the cleaned source title.
5. No rule for an outside offer's household category, or for adult, gambling or risk detection, when the model step is off.
6. No response shapes for GET /trends/{id} (proposed {"card": ...}, 404 unknown, 410 ended), the offer card or /transcribe. No Demo sentence for the trend page. All marked proposed.
7. No ticket owned the "Price seen" table. prices_seen was put in UX 19, which adds schema to its Door.
8. Proposed values: token cap 20000, title 60 and summary 120 characters, voice 60 s and 5 MB, drop reason names.
9. UX 26 adds `voice` to /health. Not in the API additions table.
10. The model check reason list lacks "CLI not installed" (UX 25).
11. Live score facts need big_saving_share = 0.15 against the reference price. [pricing] isn't in the shipped config. Confirm in UX 12.
12. tests/js/ exists only on feat/grumbles.

## Helper A (UX 06 to 09)
1. UX 07: the Demo model can never pass the check (it never calls ping). Made "demo" switchable without the check.
2. UX 07: the start model's id wasn't defined. Set to [model] name for OpenRouter and "demo" for Demo. The start model may be missing from the allow-list; `active` still shows it.
3. UX 07: departed from the per-ticket note. The request reads the model once per turn and passes it in the run config, instead of the node asking the registry (the node runs several times per turn and could mix models). build_graph's signature is unchanged.
4. UX 07: `panel` in GET /models is always true (both endpoints answer 403 when off). Drop the field or open GET /models.
5. UX 07: the Demo model is listed in the shipped config, not added in code.
6. UX 06: no reason code for an empty text reply (used `error`). Probe 2 is skipped after probe 1 fails.
7. UX 06: the no-key command could make paid calls because load_settings reads .env. The acceptance line runs `OPENROUTER_API_KEY= uv run ...`.
8. UX 09: `applied` read as "used in the best shop's total".
9. UX 09: the id pattern ^[a-z0-9-]{1,64}$ is the helper's own.
10. UX 09 adds benefit_id to BreakdownStep (compare=False). UX 12 should reuse it, not rebuild it.
11. UX 09 needs create_app to take today_fn (date.today is hard-coded).
12. UX 08 and UX 02 both mark sample data. The UX 02 line under the grid goes once UX 08 lands. UX 08 names the test that changes if 02 lands first.
13. UX 08 adds warn_chips and currency to the card shape. Warning chips go first within the 2-chip cap.
14. Ticket 01 has no separate files, tests or seam sections; helpers named them in Rules instead.
15. UX 07 is about 380 lines, with a split line.

## Helper B (UX 10 to 17)
1. Splits: UX 12 became 12a (trend picker) and 12b (GET /trends). UX 17 became 17a (polite fetcher plus doc changes) and 17b (cache, source health, probe).
2. Links to fix: UX 18, 19 and 23 say "Blocked by: UX 17". They need 17a and 17b (UX 18 needs both, for the probe). UX 13 and 16 already point to 12b.
3. UX 10: added a fourth discount mark, "open to anyone at <shop>" (held null, applied false).
4. UX 13: the chip text for list_price and lowest_seen savings is the helper's own, as is "See details ›".
5. UX 16: the sample set is rebuilt locally on GET /trends, with no fetch. Live sets are never built on a request.
6. UX 16: stale means older than refresh_hours, so "Updated … ago" also shows in off and manual mode.
7. Names the helper made up (12a, 16, 17b): drop-reason names other than no_reference_price, `resume <source id>`, and 24 cards kept / 6 served.
8. UX 17b: the probe skips terms_ok but still obeys robots.txt.
9. UX 15: the swipe thresholds (60 px / 10 px) are the helper's own.
10. ADR numbers: UX 07 and UX 17a each add an ADR. Assign the numbers in the merge.
11. Open Question 10 (a first name in the local app file) is still open. It does not block UX 14.
