# 03: All chats page

**What to build:** One page lists every conversation, newest first. A tap reopens one. It is reached from Home and from the conversation menu, and Back returns to where the shopper came from.

**Blocked by:** 02

**Status:** ready-for-agent

**Door:** None. Client only; it uses `GET /conversations` from UX 01.

**Spec:** stories 1, 6; Screen Requirements, "All chats". **Links:** gives MVP 19 (mascot in empty states) its empty list screen; this ticket draws no mascot.

## Rules

- View `history` (`?view=history&from=…`); `route` learns it.
- The page, top to bottom: a back arrow, a "New chat" button, then up to 50 rows drawn with the same helper as the "Continue" rows of UX 01.
- Entry points: on Home, an "All chats" button next to the "Continue" title once a conversation exists; in the conversation menu, "All chats" between "New chat" and "Settings".
- Back opens what `from` names (a conversation with its `c`, or Home). Without `from`: Home.
- With no conversation the page shows one line, "No chats yet. Ask anything to start one.", and no rows.
- No delete and no rename (spec, Out of Scope).

## Existing tests this changes

None expected. The button list pinned in `test_answered_question_has_no_buttons_after_reload` was already updated in UX 02; it gains "All chats".

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: `route({"view": "history"})` gives history.
- [ ] Client (AppTest): with 4 conversations, Home shows 3 rows and "All chats"; clicking it shows 4 rows, newest first.
- [ ] Client (AppTest): clicking a row opens that conversation (`view` "chat", `c` its id).
- [ ] Client (AppTest): opened from Home, Back shows Home; opened from a conversation's menu, Back shows that conversation (same `c`).
- [ ] Client (AppTest): "New chat" on the page shows Home.
- [ ] Client (AppTest): `?view=history` with no conversation shows the empty line and no row button.

## Look at by eye (evidence, not acceptance)

- The list at 420 px width with 1 and with 12 conversations, light and dark.

## Size

About 150 changed lines.
