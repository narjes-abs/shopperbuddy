# 15: Mascot: saving on the deal card

**What to build:** The deal card carries `saving` (runner-up total minus best total) and `big_saving` (at least 15 % of the runner-up total or at least 50), computed in `pricing.py` (ADR 0002), so Buddy can show Saved total and Celebrate without client-side price math. The client turns these fields into a `MascotState` in `mascot_feed.py` and only passes that `MascotState` (plus the badge text) to the mascot module. Spec: `docs/design/buddy-spec.md` ticket 5, gap 3.

**Blocked by:** none

**Status:** done (tests/test_mascot_feed.py, tests/test_deals.py)

Built on branch `feat/buddy` (owner approved the gaps); waits for review and landing. The badge change decided on 2026-11-22 (round down to whole euros, shown from 1.00 up) is already built in commit 2df0f65 and tested in `tests/test_mascot_feed.py` (`test_badge_rounds_the_saving_down_to_whole_euros`, `test_saving_under_one_euro_has_no_badge`). Thresholds stay at 15 % or 50 (decisions.md, O15).

- [x] `saving` and `big_saving` on the deal card JSON, thresholds in settings
- [x] Bounds inclusive at 15 % and 50
- [x] Badge rounds down to whole euros and shows from 1.00 up (built; was "half-up")
- [ ] Owner confirms the thresholds (decided: stay at 15 % or 50)
