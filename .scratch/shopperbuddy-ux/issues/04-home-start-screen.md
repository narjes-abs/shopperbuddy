# 04: Home start screen with suggestion chips

**What to build:** Home becomes the one start screen: Buddy and the headline, the promise line for first-timers, "Continue", and a row of suggestion chips just above the ask bar. The chips are built by the API from the catalog at run time, and a tap sends exactly the text on the chip.

**Blocked by:** 02

**Status:** ready-for-agent

**Door:** API change (new endpoint `GET /suggestions`): a one-way-door class, stop for the owner's yes. Nothing is stored. Blast radius: this branch; the Streamlit client is the only client. Undo: remove the endpoint.

**Spec:** stories 9 to 13; Screen Requirements, "Home"; Data Shapes, "Suggestion chips". Merges ideas 4 and 13 (`decisions.md`).

## Rules

- `GET /suggestions` returns `{"suggestions": [{"id", "label", "text"}]}`, built per request by a pure function from the catalog and the profile:
  1. One Deal search example: "Best price for <name>", for the product with the largest saving between its best and next-best shop total for the current profile (ties: product name). The saving is the deal card's `saving`.
  2. One Discovery example per category: "Help me choose <category>", the largest category first (ties: name).
  3. At most 4. An item longer than 40 characters is left out. `label` equals `text`. Ids: `deal-<product id>`, `choose-<category>`.
- The client holds no product or category name of its own. `STARTERS` and the two starter buttons with their captions go.
- Home, top to bottom:
  1. a header with an avatar button (key `home-settings`, help "Settings") that opens Settings;
  2. Buddy (Greet, live, 120 px) and the headline "What are you shopping for today?";
  3. the promise line, only while there is no conversation;
  4. "Continue" (UX 01);
  5. a slot for the trend section (UX 13);
  6. the chip row: a small "Try" and one button per suggestion (key `chip-<id>`);
  7. the input "Ask anything".
- A tap on a chip sends its text as the first message, on the same path as typing.
- The chip row stays in view just above the input. The builder picks the way (for example a keyed container held above the input with CSS). The private `st._bottom` is not used.
- When `/suggestions` fails: no chips, and the page still works.
- `README.md`: one row in the API table.

## Existing tests this changes

In `tests/test_streamlit_app.py`, every test that uses a starter button or the old headline:

- `test_home_state_asks_what_you_are_shopping_for`, `test_invalid_conversation_id_starts_a_fresh_conversation` (headline text, button labels).
- `test_starter_button_sends_its_example_like_chat_input`, `test_starter_shows_question_choices_and_header_badge`, `test_no_discounts_choice_shows_deal_card`, `test_reload_renders_cards_from_history`, `test_answered_question_has_no_buttons_after_reload`, `test_assistant_avatars_are_buddy_images_and_header_shows_him` and any other test that clicks "Best price for a product".

In `tests/test_streamlit_dialogs.py`: the `deal_page` helper.

Give them one shared helper that types "Best price for Sony WH-1000XM5" into the input. Count these edits in the size.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API: on the sample catalog with a fresh profile, `GET /suggestions` returns four items whose `text` values are, in order: "Best price for Sennheiser Momentum 4", "Help me choose headphones", "Help me choose laptops", "Help me choose running shoes".
- [ ] API: with `soundshop-student` held, the first `text` is "Best price for Bose QC Ultra".
- [ ] API: each of the four texts, sent as a message to the Demo model, produces a `result` event of type deal, question or compare. No chip leads to a dead end.
- [ ] Unit: a suggestion longer than 40 characters is left out; no more than four are returned.
- [ ] Client (AppTest): Home shows "What are you shopping for today?" and four chip buttons with those texts.
- [ ] Client (AppTest): clicking "Help me choose headphones" opens a conversation whose first message is that text and which shows 4 product tiles.
- [ ] Client (AppTest): the promise line is on the page with no conversation and absent once one exists.
- [ ] Client (AppTest): the avatar button opens Settings.
- [ ] Client (AppTest): with the suggestions call failing, the page has no chip button and no exception.

## Look at by eye (evidence, not acceptance)

- At 420 by 800 px: headline, chips and input are visible without scrolling, light and dark.
- With three "Continue" rows the chip row still sits just above the input.

## Size

About 300 changed lines, test updates included. Split line if it grows: the endpoint | the Home layout.
