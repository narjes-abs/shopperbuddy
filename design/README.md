# Design tokens (Calm Mint)

`tokens.json` is the single source for the look. It is tool-neutral: any client can read it.

| Token | Meaning |
|---|---|
| `color.light.*`, `color.dark.*` | `bg` page, `surface` cards and bubbles, `fg` text, `muted` secondary text, `line` borders, `accent` brand and primary buttons, `accentFg` text on accent, `soft` tinted fills, `warn` caution text, `tint1..tint4` thumbnail backgrounds (pastel blue, peach, lilac, mint; deep low-saturation in dark) |
| `radius.{sm,md,lg,pill}` | corner sizes in px |
| `font.{body,heading,mono}` | font family names |
| `space.{xs..xl}` | spacing steps in px |

## Regenerate

```
uv run python scripts/build_theme.py
```

Writes `.streamlit/config.toml` (Streamlit theme, repo root) and `clients/streamlit/theme.css` (CSS variables `--sb-*` plus component CSS). Both are committed; a test fails if they drift from the tokens. Do not edit them by hand.

## CSS variables

`--sb-<token>` in kebab case: `--sb-bg`, `--sb-accent-fg`, `--sb-tint-1`, `--sb-radius-md`, `--sb-space-lg`, `--sb-font-body`. Dark values apply under `prefers-color-scheme: dark`.

## Class names for the Streamlit client

Use these in `st.markdown(..., unsafe_allow_html=True)`:

- `.sb-orb`: the 96px gradient orb; add `.sb-orb--small` (28px) for the header.
- `.sb-home`: centred home block (orb, title, subtitle).
- `.sb-header`: header row (small orb plus app name).
- `.sb-badge`: pill label, e.g. "Demo model"; `.sb-badge--warn` for caution colour.
- `.sb-card` with `.sb-card__label`, `.sb-total` (big amount), `.sb-meta`, `.sb-next`: the deal card.
- `.sb-chip`, `.sb-chip--warn`: small pills; `.sb-breakdown`: details table (last row is the total).
- `.sb-tile` (`.sb-tile--best`), `.sb-thumb` with `.sb-thumb--1..4` (tint), `.sb-best` badge: compare grid tile. Text sits on the surface; only the thumbnail uses a tint.

Chat bubbles, the chat input and starter buttons are styled through Streamlit's `data-testid` hooks (`stChatMessage`, `stChatInput`, `stButton`), so plain `st.chat_message`, `st.chat_input` and `st.button` pick them up.

## Other clients

Read `tokens.json` and map it to your toolkit; the colour roles above are the contract.
