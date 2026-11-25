# 09: Assumption level and corrections

**What to build:** The shopper sets an assumption level with a slider. When the assistant is unsure about something it inferred, it asks one quick question with ready choices instead of saving; above the level it saves silently. A later correction moves a memory to the right memory scope.

**Blocked by:** 08

**Status:** done (tests/test_assumption.py)

- [ ] Assumption level stored in the profile, set via API and slider
- [ ] Inference below the level triggers one quick question with choices (LangGraph interrupt)
- [ ] Answering the question saves at the chosen scope
- [ ] Higher level means fewer questions
- [ ] Correction can move a memory between scopes
- [ ] Third assumption step: UX 05 ships two steps; this ticket adds the third and the ask bar control offers it
- [ ] The card or the saved memory says what was assumed
- [ ] API-seam tests cover ask, silent save, answer and correction
