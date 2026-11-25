# 16: Mascot on the onboarding badge

**What to build:** When onboarding slides exist (UI improvements idea "onboarding with three slides"), the app-icon badge on the slides shows Buddy. The onboarding code only passes a `MascotState` (for example `MascotState.GREET` on the first slide) to `mascot.render(state, size)`; it never touches classes, timers or SVG.

**Blocked by:** UX 15 (onboarding slides)

**Status:** done (tests/test_streamlit_onboarding.py)

Choice decided 2026-11-22 (`.scratch/shopperbuddy-ux/decisions.md`): slide 1 Found a deal, slide 2 Comparing, slide 3 Asking.

- [ ] Onboarding screen exists
- [ ] Badge uses `mascot.render(MascotState.<state>, <size>)`
- [ ] States per slide: `MascotState.FOUND_DEAL`, then Comparing, then Asking (decided)
