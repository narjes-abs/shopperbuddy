# 19: Mascot in empty states

**What to build:** Every empty state shows Buddy with a matching state and a short line of text: no results (Oops), no conversations yet (Idle or Greet), API down (Oops, already built on `feat/buddy`). Each screen only passes a `MascotState` to `mascot.render(state, size)`; the text carries the meaning, the mascot never does alone.

**Blocked by:** none

**Status:** done (tests/test_streamlit_history.py, tests/test_streamlit_app.py)

- [x] API down shows `render(MascotState.OOPS, 120)` under the error box
- [x] A Discovery or Deal search with no match shows Oops next to the "not in the catalog" text (live turn: the reply avatar goes Oops on a `none` result, `TurnFeed`; a reloaded reply has no stored `none` card, so it rests as Idle)
- [x] (All chats, empty: Idle 120 above the hint) Any future list screen with no items shows Idle with a one-line hint
