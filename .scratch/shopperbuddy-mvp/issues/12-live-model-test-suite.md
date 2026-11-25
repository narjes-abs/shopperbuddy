# 12: Live-model test suite

**What to build:** A small opt-in test suite runs the main conversations against the real model through OpenRouter, so prompt and model changes can be checked before milestones and the review.

**Blocked by:** 05

**Status:** done (tests/test_live_model.py)

- [ ] Live tests skipped by default and run only when explicitly asked
- [ ] Covers one Deal search and, once built, one Discovery
- [ ] Checks behaviour (no invented prices, dates shown), not exact wording
- [ ] How and when to run it is documented
