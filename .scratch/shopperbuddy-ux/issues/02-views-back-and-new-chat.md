# 02: Views in the URL, back arrow and New chat

**What to build:** The client knows which screen it shows from the URL. A conversation gets a header with a back arrow, a title pill and a menu with New chat. Going back or starting a new chat deletes nothing, and Home no longer depends on "this conversation is empty".

**Blocked by:** 01 (without the list, going Home would hide the conversation).

**Status:** ready-for-agent

**Door:** None. Client only; the API is unchanged.

**Spec:** stories 1, 2, 3, 7, 8; Information Architecture, "Navigation rules"; Screen Requirements, "Conversation".

## Rules

- New `clients/streamlit/views.py` with a pure function `route(params, has_history) -> view`. Views in this ticket: `home` and `chat`. Later tickets add theirs.
  - `view=chat` with a valid `c`: chat.
  - No `view`, a valid `c` and a conversation with history: chat (old links keep working).
  - Anything else, an invalid `c` or an unknown `view`: home, never an error.
- The Home URL carries no `c`. Sending the first message (typed or starter) creates the id, sets `view=chat&c=<id>` and sends.
- Conversation header, in the keyed horizontal container that exists (class `sb-header` stays):
  - a back button (label "←", key `nav-back`, help "Back"): opens Home;
  - the title pill: Buddy at 32 px (live), "ShopperBuddy", and a one-word "Demo" chip when the model kind is `demo`;
  - a menu (`st.popover`, key `chat-menu`) with "New chat" (opens Home) and "Settings" (opens the dialog). The ⚙ button goes.
- The sentence "Demo model: add a key in .env for real answers" leaves the page. Settings shows one line "Demo: scripted answers on sample data" when the model kind is `demo`.
- "Sample data" leaves the header and travels with the numbers: the deal card's meta line ends with "· sample data", and a compare grid is followed by one line "Prices from the sample catalog", when the card says `sample`.
- Back and New chat never call a delete; there is none.
- Home keeps its content as built (Buddy, headline, starters, "Continue").

## Existing tests this changes

In `tests/test_streamlit_app.py`:

- `test_home_state_asks_what_you_are_shopping_for` and `test_chat_input_shows_message_and_streamed_reply` (they look for "Demo model").
- `test_starter_shows_question_choices_and_header_badge` (it looks for "Sample data" in the header).
- `test_answered_question_has_no_buttons_after_reload` (it pins the button list `["⚙", "How is this calculated? ›"]`).
- `test_invalid_conversation_id_starts_a_fresh_conversation` (Home has no `c` now).

In `tests/test_streamlit_dialogs.py`: the `chat_page` helper and `test_settings_button_opens_dialog_with_slider_and_benefits` (Settings opens from the menu).

`test_deal_card_html_shows_total_shop_and_dates` stays green: its text is still part of the line.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit, `route`: `{}` gives home; `{"c": <valid>}` gives chat with history and home without; `{"view": "chat", "c": <valid>}` gives chat; `{"view": "chat", "c": "a.b"}` gives home; `{"view": "nope"}` gives home.
- [ ] Client (AppTest): sending "hello" from Home sets `view` to "chat" and a valid `c`.
- [ ] Client (AppTest): clicking Back shows the Home headline and the URL has no `c`; `GET /conversations/{id}` still returns both messages.
- [ ] Client (AppTest): "New chat" in the menu shows Home; the next message gets a different `c`; `GET /conversations` lists two conversations.
- [ ] Client (AppTest): a page opened with only `?c=<id>` of a conversation with history shows its messages.
- [ ] Client (AppTest): the conversation page has one element of class `sb-header` holding `buddy--` and "ShopperBuddy", and "Demo" with the Demo model; the page text holds no ".env".
- [ ] Client (AppTest): "Settings" in the menu opens the dialog with the discounts.
- [ ] Unit: `deal_card_html` of a card with `sample` true holds "sample data"; with `sample` false it does not.
- [ ] Client (AppTest): a compare answer is followed by "Prices from the sample catalog" exactly once.

## Look at by eye (evidence, not acceptance)

- The header stays on one line at 420 px width, light and dark.
- The browser's own back button after Back and after New chat.

## Size

About 320 changed lines, test updates included. Split line if it grows: routing and header | the two badge moves.
