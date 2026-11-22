# 10: Product page

**What to build:** One page per catalog product replaces the Details pop-up. It shows the total cost with its shop and date, how the total is made, every shop cheapest first, and which discounts and deals apply and which of them the shopper holds. A back arrow returns to where the shopper came from.

**Blocked by:** 02, 08, 09

**Status:** ready-for-agent

**Door:** None. Client only; it reads `GET /products/{id}` of UX 09.

**Spec:** stories 1, 18, 20, 21, 22, 25; Information Architecture, "Screens" and "Navigation rules"; Screen Requirements, "Product page" (sections 1 to 6; section 7 is UX 11); Content Rules; Data Shapes, "Product page". **Links:** with UX 11, unblocks MVP 18 (Buddy on the product page). Merges idea 16 and cuts "Details as a dialog" (`decisions.md`).

## Rules

- View `product` in `clients/streamlit/views.py` (UX 02's `route`): `?view=product&p=<id>&from=<view>&c=<id>`. `p` must match UX 09's id pattern `^[a-z0-9-]{1,64}$`, else Home. `from` is `home`, `chat` or `history` (UX 03's view); anything else counts as absent.
- Back (label "←", key `nav-back`, help "Back") goes to the `from` view, keeping `c` when `from` is `chat`; with no `from`, Home.
- `ApiClient.product(product_id)` calls `GET /products/{id}` and returns the body, or None on 404 (added here unless UX 09 added it).
- A new render function per screen, `render_product(client, params)`, in a new module `clients/streamlit/product_page.py`. Top to bottom:
  1. Back, the picture tile (the product's `icon` on its `tint`, class `sb-thumb--<tint>` as in UX 08's `product_card_html`), the name and the category.
  2. The total cost, large (`money()`), the shop, the arrival day (`weekday()`), "price from <day_month(found_on)>" and "sample data" when the deal says `sample`.
  3. A link button "Go to <shop>" (only for an `https://` or `http://` URL, as today).
  4. "How the total is made": the deal's `breakdown` drawn with the existing `breakdown_html`, ending in the total.
  5. "All shops": one row per item of `offers`, in the order the API gives (cheapest total first): shop, total, price, delivery, arrival day, "price from <date>". The row with `is_best` true carries a "Best" mark.
  6. "Discounts and deals": one row per item of `benefits`, with one mark:
     - `applied` true: "applied";
     - else `held` true: "you hold this";
     - else `held` false: "not yours yet", with a button "Add in Settings" (key `benefit-add-<id>`) that opens the Settings dialog;
     - else (`held` null, a deal open to anyone that is not in the best total): "open to anyone at <shop>".
     The section is hidden when `benefits` is empty.
- Every string from the API is HTML-escaped before it goes into markup (as `details_html` does today).
- The deal card's "How is this calculated? ›" and the compare tile's "Details ›" open `view=product&p=<product id>&from=chat&c=<current id>`. `details_dialog`, `render_details` and `details_html` go; `breakdown_html` and `signed_money` stay.
- An unknown product (`product()` returns None): the line "Not in the catalog" and Back. No exception.
- The page shows today's totals for today's profile. A card in a conversation stays as it was found, with its date; nothing in this ticket changes cards.
- Leaves out (Content Rules): star ratings, a crossed-out price, a percent badge, stock, colour choices, a brand line, "why it fits", Save, Track price.
- `GLOSSARY.md`: nothing new (UX 09 adds **Product page**).

## Existing tests this changes

In `tests/test_streamlit_dialogs.py` (names as on `feat/grumbles`):

- `test_how_is_it_calculated_opens_details_with_breakdown`: becomes "opens the product page with the breakdown".
- `test_details_on_first_compare_item_shows_why_it_fits`: becomes "Details › on a compare tile opens that product's page"; "why it fits" is now on the tile (UX 08).
- `test_details_html_lists_other_shops_escaped_and_found_date`: replaced by the unit test for the shop rows below.

`test_breakdown_html_signs_amounts_and_escapes` stays green.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit (seam 4), `route`: `{"view": "product", "p": "sony-wh1000xm5"}` gives product; `{"view": "product", "p": "a.b"}` gives home; `{"view": "product"}` gives home.
- [ ] Client (seam 3, AppTest): opening `?view=product&p=sony-wh1000xm5` on a fresh profile shows "Sony WH-1000XM5", "€268.99", "AudioHub", "price from 20 Nov" and "sample data".
- [ ] Client (seam 3): "How the total is made" shows the lines 279.00, −15.00 (BLACKWEEK) and 4.99, ending in 268.99.
- [ ] Client (seam 3): "All shops" lists AudioHub 268.99, TechMarkt 289.99, SoundShop 299.00, CityElectro 309.00 in that order, and only the AudioHub row has "Best".
- [ ] Client (seam 3): "Discounts and deals" shows BLACKWEEK "applied" and Student discount "not yours yet".
- [ ] Client (seam 3): with `soundshop-student` held (set through `PUT /profile`), the page shows €259.00 at SoundShop first, AudioHub 268.99 next, and Student discount "applied".
- [ ] Client (seam 3): in a conversation, after "Best price for Sony WH-1000XM5" and "No discounts", clicking "How is this calculated? ›" sets `view` to "product", `p` to "sony-wh1000xm5", `from` to "chat" and keeps `c`; clicking Back shows that conversation's messages again.
- [ ] Client (seam 3): after "Headphones for flights under €300", clicking the first tile's "Details ›" opens `p` "sennheiser-momentum-4".
- [ ] Client (seam 3): `?view=product&p=no-such-product` shows "Not in the catalog" and a Back button, and no exception.
- [ ] Client (seam 3): the page has no element whose text holds "★", "%" or a `<s>` / `<del>` tag.
- [ ] Unit (seam 4): the shop rows escape a shop name holding `<b>` and show each row's "price from" date.
- [ ] Unit (seam 4): the mark function returns "applied", "you hold this", "not yours yet" and "open to anyone at AudioHub" for the four field combinations above.
- [ ] `grep -rn "details_dialog" clients/` finds nothing.

## Look at by eye (evidence, not acceptance)

- The Sony page at 420 px width, light and dark: total large and on one line; shop rows do not wrap the total into the date.
- The four-shop list and the discount rows with and without the student discount held.
- Back from the page into a long conversation lands on that conversation, not at Home.

## Size

About 340 changed lines, the three test rewrites included. Split line if it grows: the page with sections 1 to 5 and the card links | the "Discounts and deals" section.
