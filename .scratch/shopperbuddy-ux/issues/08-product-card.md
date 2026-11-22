# 08: Product card

**What to build:** One function draws a product the same way wherever it shows: picture tile, title, at most two chips, one amount with its label, the shop, the price date and the sample mark. The compare tile is its first user and gains the reason it made the short list. The trend card of UX 13 reuses it.

**Blocked by:** None. Base for every ticket here: `feat/grumbles` landed.

**Status:** ready-for-agent

**Door:** None. Client only; the compare card's JSON already holds every field (`deal.best.found_on` gives the date).

**Spec:** stories 18, 19, 22, 25; Data Shapes, "Product card"; Content Rules 1 to 4, 6 and 7; decisions item 15 and part "Why this pick on the product page". **Links:** UX 13 draws trend cards with it; UX 10 points the "Details ›" button at the product page.

## Rules

- New `clients/streamlit/product_card.py` (seam 4, pure functions; tests in a new `tests/test_product_card.py`):
  - `ProductCardView` (frozen dataclass) with the spec's fields plus two the drawing needs (`warn_chips`, `currency`): `picture` (`{icon, tint}` or `{image}`), `badge` ("Best fit" or None), `title`, `chips` (at most 2), `warn_chips`, `note` (str or None), `amount`, `amount_label` (`total_cost` or `offer_price`), `currency`, `shop`, `found_on`, `sample`.
  - `product_card_html(view) -> str`, a pure function. Top to bottom: badge, picture tile (`sb-thumb--<tint>` with the icon), title, chips, the note as one line, the amount with its label, then "<shop> · price from <day month>" and, when `sample`, "· sample data".
  - `from_compare_item(item, currency) -> ProductCardView`, the adapter for one compare item.
- Labels: `total_cost` shows "total incl. delivery"; `offer_price` shows "price, delivery not included".
- Chips: warn chips first (`sb-chip--warn`), then the others, at most 2 in all. "Over budget" shows once, as a warning.
- The note on a compare tile is the item's `reason`, one line under the chips, except when the item is over budget (the chip already says it).
- Every string goes through `html.escape`; the `picture.image` branch is drawn as the tinted tile until UX 23 allows images.
- The card never draws a star, a review count, a crossed-out price (`<s>`, `<del>`, `line-through`), a percent sign or a countdown. There is no field for them.
- `cards_view.compare_tile_html` becomes a thin call: `product_card_html(from_compare_item(item, currency))`. The classes `sb-tile`, `sb-tile--best` and `sb-best` stay, so the theme and tests keep working.
- `render_compare` keeps its two columns and its "Details ›" button per tile; UX 10 changes where it leads.
- If UX 02 has landed, its single line "Prices from the sample catalog" under a compare grid goes: each tile now carries "sample data" next to its own number (Content Rule 7). If it has not, nothing to remove.
- Styles in `clients/streamlit/theme.css` from the existing tokens only; no generated theme file is edited.
- `GLOSSARY.md`: add **Product card**.

## Existing tests this changes

None, unless UX 02 landed first (see the last sentence). In `tests/test_streamlit_cards.py`, `test_compare_tile_html_escapes_and_marks_best_fit` and `test_over_budget_chip_shows_once_as_warning` stay green unchanged. In `tests/test_streamlit_app.py`, `test_help_me_choose_shows_four_tiles_and_best_fit` stays green (four `sb-tile`, "Best fit"). No client test checks a third metric chip on a tile, so the two-chip cap breaks none. `tests/test_streamlit_dialogs.py` checks the reason inside the Details dialog ("Why it fits", "Best battery life in this list"); the dialog is unchanged here, so it stays green. If UX 02 landed first, its test "a compare answer is followed by 'Prices from the sample catalog' exactly once" changes to "each tile shows 'sample data'".

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] `test_compare_tile_html_escapes_and_marks_best_fit` and `test_over_budget_chip_shows_once_as_warning` pass unchanged.
- [ ] Unit: `product_card_html` with `amount_label` "total_cost", amount "238.99", currency "EUR", shop "AudioHub", `found_on` "2026-11-20", `sample` true holds "€238.99", "total incl. delivery", "AudioHub", "20 Nov" and "sample data".
- [ ] Unit: with `amount_label` "offer_price" it holds "price, delivery not included" and not "total incl. delivery"; with `sample` false it holds no "sample data".
- [ ] Unit: three chips plus one warn chip give two chips, the warn chip first.
- [ ] Unit: a note is shown when given and absent when None; `from_compare_item` gives `note` None for an over-budget item and the item's `reason` otherwise.
- [ ] Unit: for a fixed set of views (with and without badge, note, sample), the HTML holds no "★", "<s>", "<del>", "line-through" and no "%".
- [ ] Unit: `from_compare_item` takes `found_on` from `item["deal"]["best"]["found_on"]` and `shop` from `item["shop"]`.
- [ ] Client (AppTest): after "Headphones for flights under €300", the best-fit tile holds "Sennheiser Momentum 4", "€238.99", "AudioHub" and the best-fit item's `reason` text from the API's compare card; the page has 4 tiles and "Best fit" once.

## Look at by eye (evidence, not acceptance)

- The compare grid at 420 px width, light and dark: two columns, the note on one line (cut, not wrapped into the amount), the shop line under the amount, the Best-fit badge not covering the picture tile.
- An over-budget tile next to a normal one: same height of the amount row.

## Size

About 200 changed lines.
