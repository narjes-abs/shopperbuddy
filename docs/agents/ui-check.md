# UI check list (Streamlit client)

Run it for every ticket that changes what the client draws. Tags: **now** means phone, check it every time. **later (flagged)** means desktop or tablet, which is not checked yet.
Check the real page in a browser. AppTest checks text only, not layout. Save shots and measurements under the task's `evidence/`.

## 1. Sizes to check

- [ ] **now** 360 x 800. Smallest common Android width, and the second most common mobile resolution worldwide [S1].
- [ ] **now** 375 x 667 (iPhone SE). Smallest common height, so it is the hardest test for "chat visible without scrolling".
- [ ] **now** 390 x 844 and 414 x 896. 414 x 896 is the most common mobile resolution worldwide [S1].
- [ ] **now** 420 x 900. The project's standing phone check; keep it for comparison with older evidence.
- [ ] **now** 320 wide. WCAG reflow width: no sideways scrolling at 320 CSS px [S2].
- [ ] **now** Landscape 667 x 375. The ask bar, chips and popover must not cover the whole page.
- [ ] **later (flagged)** 768, 1024, 1280 and 1440 wide (tablet and desktop), and 400% zoom at 1280 (equal to 320 wide) [S2].

## 2. Long, short and missing content

Quick test: in the browser console, swap text into the live page with `el.textContent = '…'.repeat(n)`. A cleaner way is a test fixture with long values. Check each case at 360 and 375.

- [ ] **now** Long product name (80+ characters, one unbroken 40-character token such as a model number). The tile title wraps to at most 2 lines and ends with "…" (`line-clamp` with `overflow: hidden`) [S3]. A token with no spaces breaks (`overflow-wrap: anywhere`) and never widens the tile [S4].
- [ ] **now** Long chat title on recent-chat rows and All chats. One line with "…" (`text-overflow` needs `overflow: hidden` and `white-space: nowrap`) [S5]. "1 d ago" stays fully visible on the right.
- [ ] **now** Long shop name and long chips ("Good noise cancelling" on a 117 px chat tile). The chip wraps or ends with "…" and stays inside the tile border. ❗️ It overflows the border today.
- [ ] **now** Big money values such as `€12,345.67` or `€1,234,567.00`. The price never wraps in the middle of the number and never pushes the tile wider.
- [ ] **now** Translated text 30 to 50% longer, and short strings up to 3 times longer [S6]. Try German-length button and chip labels: buttons grow or wrap, and nothing is cut off. Leave about 30% spare room in fixed-width controls [S7].
- [ ] **now** Very short or empty values: an empty title, a one-letter title, no result line, zero offers, no shop. There are no empty boxes, no stray "·" separators, and the card height stays sensible.
- [ ] **now** Missing image or emoji: the picture area keeps its size and tint, with no broken-image icon and no layout jump.
- [ ] **now** Many items: 6 offers, 50 chats, 4 or more chips. Spacing stays even, and the last item is not hidden under the fixed bar.
- [ ] **now** User text that looks like Markdown or HTML (`*x*`, `$5`, `<b>`) shows exactly as typed.

## 3. Layout and spacing

- [ ] **now** No sideways scrolling: `document.documentElement.scrollWidth <= innerWidth` on every page [S2].
- [ ] **now** Nothing overlaps or is cut off. For each card, chip and button, check that the child's box sits inside its parent's box (`getBoundingClientRect`), and check the fixed chips and ask bar against the last card.
- [ ] **now** The main chat is visible without scrolling at 375 x 667. The latest reply and the ask bar are both on screen.
- [ ] **now** Sizes follow the screen. Widths use %, fr or flex, not fixed px wider than 320, and fixed heights only where the text is clamped. Fixed heights clip text when users change text spacing [S8].
- [ ] **now** Tight text padding. The content-to-edge padding is the same on all four sides and taken from the tokens. No accidental gaps come from Streamlit's default margins (measure them; do not judge by eye).
- [ ] **now** Alignment. Left edges line up down the page, rows are vertically centred (thumb and dots, title and date), and numbers are right-aligned where they are compared.
- [ ] **now** Good use of space. Equal gaps between repeated items (measure row and column gaps), and no large empty bands below the last item.
- [ ] **now** One corner-radius scale. Use only `--sb-radius-*` tokens, and list any other `border-radius` values with `getComputedStyle`.
- [ ] **now** Light and dark both read well. Text on tinted chips and on the accent colour passes contrast.

## 4. Touch and input

- [ ] **now** Tap targets are at least 24 x 24 CSS px (WCAG 2.5.8 minimum) [S9]. Aim for 44 pt (Apple) or 48 dp (Material) on primary controls, with at least 8 dp between targets [S10][S11].
- [ ] **now** The whole card is the tap target where a card opens something. Hit-test a grid of points on each card (as in `evidence/banner-tap`).
- [ ] **now** No hover-only information. A phone has no hover, so any tooltip text must also appear somewhere that can be tapped or seen.
- [ ] **now** The chat input font is at least 16 px, or iOS Safari zooms the page when the field is focused [S12]. Never turn off pinch-zoom (`user-scalable=no`).

## 5. Keyboard, viewport and safe areas (phone browsers)

- [ ] **now** Full-height boxes use `dvh` or `svh`, not `vh`. On phones `100vh` is taller than the visible area when the page loads [S13][S14]. These units work in Safari 15.4+, Chrome 108+ and Firefox 101+ [S15].
- [ ] **now** Keyboard open over the chat input (real device or a Playwright iPhone/Pixel preset). The ask bar stays visible above the keyboard and the reply being typed is not covered. Android Chrome shrinks only the visual viewport by default (`interactive-widget=resizes-visual`), and `position: fixed` bars can end up behind the keyboard [S16][S17]. Use `VisualViewport` to measure [S18].
- [ ] **now** Safe areas. On a notched iPhone the fixed ask bar and chips clear the home indicator. That needs `padding-bottom: env(safe-area-inset-bottom, 0px)`, and with `viewport-fit=cover` the insets must be used [S19][S20].
- [ ] **now** Scroll bounce and chaining. Scrolling inside the page's scroll box must not pull the whole page or start pull-to-refresh. Use `overscroll-behavior: contain` on inner scroll boxes [S21].
- [ ] **now** Text zoom at 200% (browser zoom, plus iOS larger text). No text is cut off and nothing overlaps; one column is fine [S22].
- [ ] **now** Text spacing override (line height 1.5, letter spacing 0.12 em, word spacing 0.16 em). No text is lost [S8].

## 6. Browsers: headless vs real device

- [ ] **now** Headless Chromium at each width (current preview tools). Covers layout, overlap, gaps and hit-tests.
- [ ] **now** Headless WebKit with Playwright's `devices['iPhone 13']` and Chromium with `devices['Pixel 7']`. The presets set viewport, `isMobile` and `hasTouch` [S23]. They catch most Safari layout differences.
- [ ] **now (real device, before a demo)** Keyboard behaviour, safe areas, the 16 px focus zoom, scroll bounce and the address bar collapsing. Emulation does not reproduce these reliably.
- [ ] **later (flagged)** Desktop Chrome, Safari, Firefox and Edge at 1280 and 1440. Check hover states, the wide-screen padding rules (`min-width: 481px`) and keyboard Tab focus order.

## 7. Fix at the root (UI and backend)

- [ ] **now** Every visual value (colour, space, radius, font size, shadow) comes from `design/tokens.json` (via `scripts/build_theme.py`) or the shared sizing formula. A component has no one-off px values and no `!important`.
- [ ] **now** A UI bug is fixed in the token or the shared widget rule (for example the one product-tile rule), not only where it showed up. Afterwards, re-check every screen that uses that token or rule.
- [ ] **now** A backend bug is fixed where the wrong state first appears, not patched in the client. Search for every caller of the changed function and check each one.
- [ ] **now** A guard or workaround is only kept when the state it handles is legitimate. Otherwise remove the cause and drop the guard.

## Sources

- [S1] https://gs.statcounter.com/screen-resolution-stats/mobile/worldwide/
- [S2] https://www.w3.org/WAI/WCAG21/Understanding/reflow.html
- [S3] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/line-clamp
- [S4] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/overflow-wrap
- [S5] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/text-overflow
- [S6] https://www.w3.org/International/articles/article-text-size.en.html
- [S7] https://www.w3.org/wiki/GeoGettingStartedwithI18n
- [S8] https://www.w3.org/TR/WCAG22/ (1.4.12 Text Spacing)
- [S9] https://www.w3.org/WAI/WCAG22/Understanding/target-size-minimum.html
- [S10] https://developer.apple.com/design/tips/
- [S11] https://m3.material.io/foundations/designing/structure
- [S12] https://css-tricks.com/16px-or-larger-text-prevents-ios-form-zoom/
- [S13] https://web.dev/blog/viewport-units
- [S14] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Values/length
- [S15] https://caniuse.com/viewport-unit-variants
- [S16] https://developer.chrome.com/blog/viewport-resize-behavior
- [S17] https://developer.mozilla.org/en-US/docs/Web/HTML/Viewport_meta_tag
- [S18] https://developer.mozilla.org/en-US/docs/Web/API/VisualViewport
- [S19] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Values/env
- [S20] https://developer.mozilla.org/en-US/docs/Web/HTML/Reference/Elements/meta/name/viewport
- [S21] https://developer.mozilla.org/en-US/docs/Web/CSS/Reference/Properties/overscroll-behavior
- [S22] https://www.w3.org/WAI/WCAG22/Understanding/resize-text.html
- [S23] https://playwright.dev/docs/emulation
