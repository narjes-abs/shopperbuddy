# 17: Mascot in the home centre of the trending grid

**What to build:** When the home page gains the trending grid (UI improvements idea 10, "Trending home grid (Explore)"), Buddy keeps his place in the home centre above or beside the grid. The home code only passes a `MascotState` (Greet on arrival, Searching while trends load, Oops when they fail) to the mascot module.

**Blocked by:** the trending grid ticket (not written yet)

**Status:** needs-info

- [ ] Trending grid exists
- [ ] Home centre uses `mascot.render(MascotState.<state>, 120, live=True)` and feeds load states through the page runtime
- [ ] Placement next to the grid at phone width (owner's choice)
