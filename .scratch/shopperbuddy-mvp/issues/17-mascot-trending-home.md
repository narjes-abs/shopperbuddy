# 17: Mascot in the home centre of the trending grid

**What to build:** When the home page gains the trending grid (UI improvements idea 10, "Trending home grid (Explore)"), Buddy keeps his place in the home centre above or beside the grid. The home code only passes a `MascotState` (Greet on arrival, Searching while trends load, Oops when they fail) to the mascot module.

**Blocked by:** UX 13 (trend grid on Home)

**Status:** ready-for-agent (Still open: trending grid is not on Home, it lives on the Worth a look tab; Buddy-above-grid placement and the failed-load rule are not built)

Choice decided 2026-11-22 (`.scratch/shopperbuddy-ux/decisions.md`): Buddy stays above the grid; Greet, then Idle; never Oops for the optional section.

- [ ] Trending grid exists
- [ ] Home centre uses `mascot.render(MascotState.<state>, 120, live=True)` and feeds load states through the page runtime
- [ ] Buddy above the grid at phone width; Greet then Idle; a failed trend load shows nothing, never Oops (decided)
