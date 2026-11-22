# 15: Mascot: saving on the deal card

**What to build:** The deal card carries `saving` (runner-up total minus best total) and `big_saving` (at least 15 % of the runner-up total or at least 50), computed in `pricing.py` (ADR 0002), so Buddy can show Saved total and Celebrate without client-side price math. The client turns these fields into a `MascotState` in `mascot_feed.py` and only passes that `MascotState` (plus the badge text) to the mascot module. Spec: `docs/design/buddy-spec.md` ticket 5, gap 3.

**Blocked by:** none

**Status:** ready-for-human

Built on branch `feat/buddy` (owner approved the gaps); waits for review and landing.

- [x] `saving` and `big_saving` on the deal card JSON, thresholds in settings
- [x] Bounds inclusive at 15 % and 50
- [ ] Owner confirms the thresholds and the "+€" badge rounding (half-up, whole euros)
