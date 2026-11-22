# 01: Conversation list and "Continue" on Home

**What to build:** The API keeps a small index of conversations (title, last activity, last result) and lists them. Home shows the three most recent under "Continue"; a tap reopens one. A shopper who leaves a conversation can always find it again.

**Blocked by:** None. Base for every ticket here: `feat/grumbles` landed (Buddy mascot module, `status` and `none` events, `saving` on the deal card).

**Status:** ready-for-agent

**Door:** API change (new endpoint `GET /conversations`) and schema (new table in the app SQLite file). Both are one-way-door classes in `.claude/rules/flow-project.md`: stop for the owner's yes. Nothing existing is changed or migrated; the threads file is only read. Blast radius: this branch; the only API client is the Streamlit client; `data/` is local and git-ignored. Undo: drop the table, remove the endpoint.

**Spec:** stories 3, 4, 5; Data Shapes, "History list"; caching table, "Conversation list".

## Rules

- Table `conversations`: `id` (primary key), `title`, `created_at`, `updated_at`, `last_result` (JSON or null), `about` (JSON or null; UX 11 fills it, so no later schema change).
- `POST /conversations/{id}/messages` writes it: at the start of a turn (a new row with the title, or a newer `updated_at`), and at the end (`last_result`, when the turn produced a deal or compare card). A turn that fails keeps its row.
- Title: the first shopper message, white space collapsed, at most 60 characters, the last one "…" when cut.
- `last_result`: from the turn's last deal or compare card: `type`, `product_name`, `total_cost`, `currency`, `shop`, `found_on`. For a compare card, the best fit; a compare card without a best fit changes nothing. Strings are copied from the card; nothing is computed.
- At API start, a conversation found in the threads file and missing in the table gets a row (title from its first shopper message, `last_result` from its last card). Use the checkpointer's public listing; do not read its tables directly.
- `GET /conversations?limit=`: newest first; default 20; 1 to 50, else 422.
- The time comes from an injected clock, like `today_fn` in the tools.
- A title is the shopper's own words: it is never written to a log.
- Client: `ApiClient.conversations(limit)`. Home shows "Continue" with up to 3 rows. A row is a button (key `continue-<id>`) showing the title, the last result (formatted with `money()` and `day_month()`: "Sony WH-1000XM5 · €268.99 at AudioHub · price from 20 Nov") and how long ago (pure function `ago(now, then)`). A click opens that conversation.
- The section is hidden when the list is empty or the call fails.
- `README.md`: one row in the API table.

## Existing tests this changes

None expected: a fresh test API has no conversations, so `test_home_state_asks_what_you_are_shopping_for` still sees exactly the two starter buttons.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API: with `benefits_answered` true, one turn "Best price for Sony WH-1000XM5" on `c1`; `GET /conversations` returns one item with `id` "c1", `title` "Best price for Sony WH-1000XM5", `about` null and `last_result` equal to `{"type": "deal", "product_name": "Sony WH-1000XM5", "total_cost": "268.99", "currency": "EUR", "shop": "AudioHub", "found_on": "2026-11-20"}`.
- [ ] API: a turn "Headphones for flights under €300" gives `last_result.type` "compare", `product_name` "Sennheiser Momentum 4", `total_cost` "238.99".
- [ ] API: a later turn "hello" on the same conversation keeps that `last_result` and moves `updated_at` forward (fake clock).
- [ ] API: two conversations come back newest first; `limit=1` returns one; `limit=0` and `limit=51` answer 422.
- [ ] API: a first message of 100 characters gives a title of 60 characters ending in "…".
- [ ] API: a new app on the same files returns the same list.
- [ ] API: a conversation that exists only in the threads file (the table is empty) is listed after a new app starts.
- [ ] API: a turn whose model raises (as in `test_a_failing_model_ends_the_stream_with_one_safe_error_event`) still leaves the conversation listed with its title.
- [ ] API: the captured log output of a turn does not contain the title text.
- [ ] Unit: `ago` returns "just now", "5 min ago", "2 h ago" and "3 d ago" for the matching gaps.
- [ ] Client (AppTest): with one finished conversation, a fresh page shows "Continue" and the title; clicking the row shows that conversation's messages and the URL value `c` equals its id.
- [ ] Client (AppTest): with no conversation, the page has no "Continue".

## Look at by eye (evidence, not acceptance)

- Home with 0, 1 and 3 conversations at 420 px width, light and dark.
- A long title cuts cleanly; the result line does not wrap into the time.

## Size

About 330 changed lines. Split line if it grows: the API part (table, endpoint, start-up fill) | the client part ("Continue").
