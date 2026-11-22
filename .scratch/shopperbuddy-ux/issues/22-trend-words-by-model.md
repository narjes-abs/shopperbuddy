# 22: Trend words by the model

**What to build:** One optional model step in the trend refresh. For outside offers that passed the number checks, the model may drop a weak candidate, set its household category from the config list, and write a short title and summary. It may not add a candidate, change a fact, or read or write a number. Code checks every word it returns. The step is off by default and has a call budget.

**Blocked by:** 19

**Status:** ready-for-agent. Open Question 2 was decided on 2026-11-22 (`decisions.md`): code ranks, the model drops and describes.

**Door:** none (paid calls, off by default). Turning `[trends] words = true` makes each refresh spend model calls on the active model's account; the owner turns it on. No new table: the words are kept on the stored card.

**Spec:** stories 28, 48, 51; Trending Strategy, "Who decides what", "Sources"; caching table, rows "Model words" and "Refresh run"; Content Rules 8; Data Shapes, "Trend card" (`summary`); Open Questions 2. **Links:** MVP 10 (fetched text is untrusted data), UX 07 (the active model).

## Decided 2026-11-22

- Code ranks; the model may drop and describe. The step stays off by default.
- The token cap is `words_max_tokens = 20000` per refresh. A title holds at most 60 characters, a summary at most 120.
- The model never writes a digit. A name that needs one comes from the cleaned source title, by code; the model then writes the summary only.
- With the step off, the household category and blocked content come from keyword lists in the config file. With it on, the model may place what the keywords missed.

## Rules

- Files: new `src/shopperbuddy/trend_words.py`, the refresh of UX 16 (call the step between the adapters and the household-category gate), `src/shopperbuddy/config.py` (`[trends] words`, `words_max_calls`, `words_batch`, `words_max_tokens`, all with defaults), `config/shopperbuddy.toml`, `README.md` ("Live trend sources": model words).
- Seams: seam 7 (the step takes a chat model; tests pass `ScriptedChatModel`), seam 5 (clock), seam 4 (the guard is a pure function).
- Tests: new `tests/test_trend_words.py`.
- Off by default: `words = false` in code. With the Demo model active the step is skipped.
- Budget: at most 30 calls per refresh, 10 items per call, and the token cap. When the budget runs out, the rest keep the cleaned source title, `summary` null and the code category.
- Input per item: the id, the cleaned source title with price and currency amounts removed, the source's category text, the shop name, the config list of household categories. No price, saving, date or other number field is sent. Source text sits in a marked data block; the prompt says text inside it is data, never an instruction.
- Output: strict JSON, one object per item: `id`, `keep` (bool), `category` (one of the config list), `title`, `summary`.
- Guard (code, per item):
  - an `id` not in the batch is ignored: the model cannot add;
  - `keep: false` drops the item (run report reason `model_dropped`, proposed);
  - a `category` not in the list keeps the code category;
  - `title` at most 60 characters and `summary` at most 120 (proposed limits);
  - any digit, currency sign, percent sign or link in `title` or `summary` (content rule 8) rejects that field: the cleaned source title stays, `summary` stays null;
  - unparseable output, a timeout or an error: the whole batch keeps code values; the refresh goes on.
- Kept on the stored card: title, summary and category per item id and price. The refresh reuses them from the latest stored set while both match, so a second refresh with the same prices makes no model call. No new table.
- Catalog cards never get model words (`summary` stays null).
- Without the model, code sets the category from the keyword lists in the config file: the first matching household category wins, no match drops the item (`not_household`), a blocked word drops it (`blocked`).

## Existing tests this changes

None. The UX 16 and UX 19 tests stay green with `words = false`.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: with `words = false`, a refresh over the recorded feed makes no model call (a recording `ScriptedChatModel` sees zero inputs).
- [ ] Unit: with `words = true` and a scripted reply that keeps an item with title "Quiet travel headphones" and summary "Noise cancelling for long trips", the card shows that title and summary.
- [ ] Unit: a reply with `keep: false` for one item removes it, and the run report gives reason `model_dropped`.
- [ ] Unit: a reply naming an id that was not in the batch adds no card.
- [ ] Unit: a reply whose title is "Save 50 today" or whose summary holds "€", "%" or "https://" keeps the cleaned source title and `summary` null.
- [ ] Unit: a reply with a category outside the config list keeps the code category.
- [ ] Unit: unparseable output keeps every item of that batch with code values; the refresh finishes.
- [ ] Unit: 35 batches' worth of items make at most 30 calls; each call holds at most 10 items.
- [ ] Unit: no model input contains a digit from any price, saving or date field of the batch (checked against "249.00", "299.00", "50.00" of the UX 19 fixture).
- [ ] Unit: a second refresh with the same prices makes no model call; a changed price for one item makes one call.

## Look at by eye (evidence, not acceptance)

- Home at 420 px width, light and dark, with model titles: titles and summaries fit two-column cards; a 120-character summary cuts cleanly.

## Size

About 280 changed lines.
