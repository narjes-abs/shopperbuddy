# 13: "Worth a look today" on Home

**What to build:** Home shows up to six trend cards under "Worth a look today", two columns at phone width, each drawn with the shared product card: picture, title, at most two chips that say in money why it is there, one amount with its label, the shop and the date. A tap opens the item's product page; from there one tap asks a question (UX 11).

**Blocked by:** 04, 08, 10, 12b

**Status:** ready-for-agent

**Door:** None. Client only; it reads `GET /trends` of UX 12b.

**Spec:** stories 26, 27, 30, 34, 35; Screen Requirements, "Home" (section 5 and States); Trending Strategy, "What the shopper sees"; Data Shapes, "Trend card" and "Product card"; Content Rules 2, 3, 4, 6, 7. **Links:** unblocks MVP 17. Open Question 3 was decided on 2026-11-22: a tap opens the page.

## Rules

- `ApiClient.trends()` calls `GET /trends`; any HTTP error or bad body returns None.
- Home fills the slot UX 04 left for the trend section, between "Continue" and the chip row.
- Section title "Worth a look today". When `source` is "sample", a "Sample data" mark sits on the title. When `stale` is true, "Updated <ago(now, built_at)>" (UX 01's `ago`) sits on the title; never when `stale` is false.
- Up to 6 cards in two columns (`st.columns(2)`, which stacks at narrow widths only if the builder lets it; the look is checked by eye).
- Each card is UX 08's `product_card_html`, through a new adapter `from_trend_card(card) -> ProductCardView` in `clients/streamlit/product_card.py`: `picture`, `title`, `chips` from `reasons_to_chips`, `amount`, `amount_label`, `currency`, `shop`, `found_on`, `sample`; `note` None, `badge` None, `warn_chips` empty.
- Pure function `reasons_to_chips(reasons, currency) -> list[str]`, at most 2, in the order given:
  - `saving` against `next_shop`: "€30.01 less than the next shop";
  - `saving` against `list_price`: "€50.00 under the shop's list price";
  - `saving` against `lowest_seen`: "€20.00 below the lowest price seen";
  - `deal`: its name, for example "BLACKWEEK";
  - `your_benefit`: "With your <name, lower-cased>", for example "With your student discount";
  - `ends`: "Ends <weekday> <day_month>", for example "Ends Sun 29 Nov";
  - an unknown kind: no chip.
- A tap: one button per card (key `trend-<id>`, label "Details ›"). `target.kind` "product" opens `view=product&p=<target.id>&from=home`. A card whose `kind` is unknown is drawn from the shared fields, with a link to `source.url` when it is `https://`, and no button.
- The section is hidden when the call fails or `cards` is empty. A failed call shows no error and Buddy stays as he is (no Oops for a missing optional section).
- The client keeps no copy of prices or cards between reruns: every Home render reads `GET /trends`.
- Content Rules: no crossed-out price, no percent badge, no countdown, no rating on a card.

## Existing tests this changes

Home tests that count every button on the page must count by key prefix instead, because Home now holds `trend-` buttons with the test API's sample cards. On `feat/grumbles` none pins the full Home button list after UX 04; if UX 04's Home tests do, they change here. `test_home_centre_shows_buddy_greeting` stays green.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (seam 4): `reasons_to_chips` returns "€30.01 less than the next shop" and "BLACKWEEK" for Sennheiser's reasons; "With your student discount" for `your_benefit` "Student discount"; "Ends Sun 29 Nov" for `ends` "2026-11-29"; nothing for kind "mystery"; never more than 2.
- [ ] Client (seam 3, AppTest): Home on a fresh profile shows "Worth a look today", "Sample data", and three cards titled "Sennheiser Momentum 4", "Sony WH-1000XM5" and "Lenovo Yoga Slim 7", in that order.
- [ ] Client (seam 3): the Sennheiser card shows "€238.99", "AudioHub", "price from 20 Nov" and "€30.01 less than the next shop".
- [ ] Client (seam 3): clicking `trend-sample:sennheiser-momentum-4` sets `view` "product", `p` "sennheiser-momentum-4", `from` "home"; Back shows the Home headline.
- [ ] Client (seam 3): with `/trends` answering 500 (a test API whose trends call fails), Home has no "Worth a look today", still shows the chips and the input, and raises no exception.
- [ ] Client (seam 3): with `stale` false the page has no "Updated"; a unit test of the title helper with `stale` true and `built_at` 9 hours before `now` gives "Updated 9 h ago".
- [ ] Unit (seam 4): a card dict of `kind` "mystery" is drawn with its title and amount, and no button.
- [ ] Unit (seam 4): the card markup of every sample card holds no "%", "★", `<s>` or `<del>`.

## Look at by eye (evidence, not acceptance)

- Home at 420 px width, light and dark: two cards per row, titles cut cleanly, chips on at most two lines, the chip row and input still just above the bottom.
- Home with 1, 3 and 6 cards; Home with the trends call failing.

## Size

About 230 changed lines.
