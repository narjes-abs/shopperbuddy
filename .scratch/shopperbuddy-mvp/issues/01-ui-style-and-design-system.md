# 01: UI style and design system

**What to build:** The shopper sees one consistent, calm look across every screen. The owner decides the visual style and a small design system before any UI is built: design tokens (colours, type scale, spacing, radius, light and dark) kept tool-neutral so later Flutter, React Native or native iOS clients reuse them, plus the look of the core pieces: chat, result card, "How?" view, quick-question choices, assumption level slider, remembered-facts list. The tokens are then mapped to the Streamlit theme and custom styling.

**Blocked by:** None (can start immediately)

**Status:** ready-for-human

- [ ] Owner has chosen the visual style (mood, references or an existing design system)
- [ ] Design tokens written down in a tool-neutral format, light and dark
- [ ] Each core piece has a described or sketched look
- [ ] Mapping from tokens to the Streamlit theme and styling is noted
- [ ] Decision recorded in `intent.md` (and an ADR if it is hard to reverse)

## Comments

- 2026-11-21: Owner chose visual style **Option A, Calm Mint** (`docs/design/style-options.html`). Flow draft and UX hints in `docs/design/flow-draft.html` and `docs/design/ux-hints.md` (hints, not final). Still open: tokens file, Streamlit mapping, decision line in `intent.md`.
