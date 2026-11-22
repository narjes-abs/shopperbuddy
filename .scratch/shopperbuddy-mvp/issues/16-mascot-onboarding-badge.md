# 16: Mascot on the onboarding badge

**What to build:** When onboarding slides exist (UI improvements idea "onboarding with three slides"), the app-icon badge on the slides shows Buddy. The onboarding code only passes a `MascotState` (for example `MascotState.GREET` on the first slide) to `mascot.render(state, size)`; it never touches classes, timers or SVG.

**Blocked by:** the onboarding slides ticket (not written yet)

**Status:** needs-info

- [ ] Onboarding screen exists
- [ ] Badge uses `mascot.render(MascotState.<state>, <size>)`
- [ ] Which state per slide (owner's choice)
