# 20: Review nice-to-haves from the mascot branch (N1 to N4)

**What to build:** Close the four Nice to have findings of the `feat/grumbles` review (`docs/work/2026-11-22-grumbles/review.md`), decided on 2026-11-22 to be done as one small ticket (`.scratch/shopperbuddy-ux/decisions.md`, O15).

**Blocked by:** none

**Status:** done (tests/test_config.py, tests/test_streamlit_app.py)

- [ ] N1: a bad `[pricing]` value (not a number, or a negative share) is rejected with an error that names the setting (`src/shopperbuddy/config.py`), with tests at the edges (0, negative, text)
- [x] N2: glossary entries for Saving, Big saving and Mascot state (done in F0, together with the UX spec terms)
- [ ] N3: the comment in `clients/streamlit/mascot/controller.js` no longer says it paints "the newest assistant avatar image"; it says it paints the avatars marked live
- [ ] N4: an AppTest checks that the streamed avatar carries `data-buddy-live`
