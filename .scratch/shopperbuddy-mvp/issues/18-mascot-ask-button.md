# 18: "Ask Buddy" button on the product detail page

**What to build:** A product detail page gets an "Ask Buddy" button with a small Buddy icon; clicking it opens the chat about that product. The page only passes a `MascotState` (Idle at rest, Listening on hover or focus) to the mascot module.

**Blocked by:** the product detail page ticket (not written yet)

**Status:** needs-info

- [ ] Product detail page exists
- [ ] Button icon uses `mascot.render(MascotState.<state>, 32, decorative=True)` with a text label on the button
- [ ] What the chat says first when opened from a product (owner's choice)
