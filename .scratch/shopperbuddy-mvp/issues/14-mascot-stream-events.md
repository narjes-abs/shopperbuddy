# 14: Mascot: status and none events in the reply stream

**What to build:** The reply stream tells the client when a tool starts (`status` `{"phase": "searching"}`) and when a tool found nothing (`result` with `type: "none"`), so Buddy can show Searching and Oops from real events. The client maps these events to a `MascotState` in `clients/streamlit/mascot_feed.py` and only passes that `MascotState` to the mascot module. Spec: `docs/design/buddy-spec.md` ticket 4, gaps 1 and 2; ADR 0003.

**Blocked by:** none

**Status:** done (tests/test_mascot_feed.py)

Built on branch `feat/buddy` (owner approved the gaps); waits for review and landing.

- [x] `status` searching sent once per request, before the turn's first `result`
- [x] `none` results streamed, never listed in history
- [x] Client skips event kinds it does not handle
- [x] ADR 0003 updated (still Proposed)
- [ ] Owner accepts or replaces ADR 0003
