# Lessons seen

Read by: stack-learn. One line per mistake a task made or caught: date · task · what went wrong · where it was caught. A line seen a second time becomes a proposal.

- 2026-11-21 · first-demo · builder subagent wrote validation and error handling before their tests (ticket 02) · build, mutation check
- 2026-11-21 · first-demo · builder's red run for ticket 04 was not copied into the log, so it could not be shown later · verify, red check by mutation
- 2026-11-21 · first-demo · `uvicorn` could not import the package: the editable-install .pth was hidden and skipped · build, first run of scripts/dev.sh
- 2026-11-21 · first-demo · UI defects passed every test (dark text on the green bubble, dark spot on the orb in dark mode, developer toolbar shown) · build, looking at rendered screenshots
- 2026-11-21 · first-demo · Streamlit listened on all network interfaces while the API was bound to 127.0.0.1 · verify, security pass
- 2026-11-21 · first-demo · client did not mirror the API's input rules (4000-char limit, conversation id), so rejections showed the wrong message · review R1, R2
- 2026-11-22 · flow-screens · UI defects passed every test again (question sentence shown twice, "Over budget" chip twice, breakdown bolded Shipping instead of a total, gear on its own row at phone width) · build, looking at rendered screenshots (repeat: see lessons.md)
- 2026-11-22 · flow-screens · two ways to set the same state disagreed: Settings saved a discount without marking the quick question answered · review R1
- 2026-11-22 · flow-screens · design text for the Demo reply and the question card was the same sentence, so both showed · build, screenshots
