# 18: "Ask Buddy" button on the product detail page

**What to build:** A product detail page gets an "Ask Buddy" button with a small Buddy icon; clicking it opens the chat about that product. The page only passes a `MascotState` (Idle at rest, Listening on hover or focus) to the mascot module.

**Blocked by:** UX 10 and UX 11 (product page, ask bar on it)

**Status:** done (tests/test_streamlit_product.py)

Choice decided 2026-11-22 (`.scratch/shopperbuddy-ux/decisions.md`): the entry is the ask bar of UX 11; nothing is said until the shopper asks; the icon is Idle, Listening on focus.

- [ ] Product detail page exists
- [ ] Button icon uses `mascot.render(MascotState.<state>, 32, decorative=True)` with a text label on the button
- [ ] Nothing is said until the shopper asks; the entry is the ask bar of UX 11 (decided)
