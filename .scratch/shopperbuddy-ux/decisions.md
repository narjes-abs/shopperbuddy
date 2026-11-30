# Decisions: the owner's UI ideas, one by one

Source: `docs/work/2026-11-22-ui-improvements/ideas.md` (four quotes, items 1 to 16) and owner references 1, 2 and 3 (2026-11-22). Spec: `spec.md`. Tickets: `issues/`. "UX 05" is a ticket of this folder; "MVP 09" is a ticket of `.scratch/shopperbuddy-mvp/issues/`.

The test for every idea: does it help a household shopper decide what to buy, see where to buy it, or come back to an answer? Course requirements in the course brief come first.

Verdicts:

- **keep**: built as asked.
- **merge**: built as part of another idea.
- **defer**: later; the row says what it waits for.
- **cut**: not built; the row says why.

## Items 1 to 16

| # | Idea | Verdict | Reason in one line | Tickets |
|---|---|---|---|---|
| 1 | Back button on every screen past home | keep | A shopper who went forward must always get back; today there is no way. | UX 02, 03, 10, 21 |
| 2 | New chat / restart | keep | A new question should not land in an old conversation. Nothing is deleted, so no "are you sure?". | UX 02 |
| 3 | Chat history list | keep | Conversations are saved but cannot be found again. Cheapest fix with the most value, so it is the first slice. | UX 01, 03 |
| 4 | Chat start screen: buddy centred, headline, chips above the input | merge | Merged with item 13 into one Home. A second start screen would cost a tap and say the same thing. | UX 04 |
| 5 | Chat screen layout | keep | Back arrow, title pill, menu. The conversation itself stays as built. | UX 02 |
| 6 | Assumption level in the chat bar | keep | It belongs where the shopper types. Two steps now, because only two behave differently today; the third comes with MVP 09. | UX 05 |
| 7 | Voice input | defer | Useful on a phone, but it needs a speech-to-text provider (cost, and audio leaves the machine). Waits for the owner. | UX 26 |
| 8 | Model picker in the input bar | merge | Merged into the developer's model switch. The model does no price math, so a shopper gains nothing from choosing one. | UX 07, UX 24 |
| 9 | Model backend switch: OpenRouter or Claude CLI | keep | Check first, then switch, from an allow-list in the config file. The Claude CLI backend itself waits for the owner. | UX 06, 07, UX 25 |
| 10 | Trending home grid (Explore) | keep | Gives a shopper without a product in mind a reason to open the app. Picked at run time: from the catalog first, then from live sources. | UX 12a, 12b, 13, 16, 17a, 17b, UX 18 to 23 |
| 11 | Onboarding (3 slides) | keep | Short, honest and never blocking: "Get started" works from the first second, and the slides promise only what works today. | UX 15 |
| 12 | Username, asked once | keep | Optional, asked once under the slides, used in the greeting only, never sent to the model. | UX 14 |
| 13 | Home tab redesign | merge | Merged with item 4 into one Home. Of the "For you" list, only "Continue a chat" has data today. | UX 01, 04, 13 |
| 14 | Bottom menu bar | defer | Two real destinations do not need a bar, and the ask bar owns the bottom edge. Waits for a third real destination. | none |
| 15 | Product and promo card pattern | keep | One card everywhere, with our facts: total cost, shop, reason. No stars, crossed-out prices, percent badges or countdowns. | UX 08 |
| 16 | Product detail page | keep | One deep view replaces the Details pop-up: every shop, the math, the shopper's discounts, and a way to ask. | UX 09, 10, 11 |

## Parts of ideas

Smaller pieces inside the items and the three references.

| Part | From | Verdict | Reason |
|---|---|---|---|
| "Ask Me Anything" pill | reference 2 | merge | It is the ask bar: the same input as in a conversation, already on Home. One tap less. |
| Three action tiles | reference 2, item 13 | merge | Same job as the suggestion chips. Two sets of entry points would be clutter. |
| Event-code card | reference 2 | cut | No use in a shopping assistant. |
| Bell and magic-wand buttons | reference 2 | cut | Nothing to notify and no job for a wand. A button without a job is noise. |
| Avatar dropdown | reference 2 | cut | One shopper, no login. The avatar opens Settings. |
| Attach button and image input | reference 2, item 13 | defer | Needs a model that reads pictures and product matching. Waits for a larger catalog. |
| "+" button in the input | reference 1, item 2 | cut | It reads as "attach". New chat sits in the conversation menu. |
| Skip button on onboarding | reference 2 | cut | Not needed: "Get started" is on every slide. |
| Photos on the onboarding slides | reference 2, quote 3 | defer | Drawn shapes of the real cards now: true to the app and no licence question. Photo samples if the owner asks. |
| Name field on the last slide | item 12 | merge | Sits under the slides, so it is asked once whichever slide shows. |
| Placeholder name such as "Smart Shopper" | item 12 | cut | A made-up name shown as the shopper's own is not theirs. No name means no greeting line. |
| Star ratings and review counts | reference 3, items 15 and 16 | cut | No real source. Never invented. |
| Crossed-out old price and percent badge | reference 3, item 15 | cut | No price history, so a "was" price would be made up. A saving is shown in money, against something named. |
| Stock countdown, flash-deal timer, "34% claimed" | reference 3 | cut | No such data, and false urgency costs trust. A real end date shows as a date. |
| Colour swatches | reference 3 | cut | Not part of a deal decision. |
| Promo banner carousel as a hero | reference 3, item 15 | cut | A second drawing of the same cards. A carousel hides what a grid shows at once. |
| Categories, Cart and Orders tabs | reference 3 | cut | No checkout, and ten products need no category screen. |
| Delivery-location row | reference 3 | cut | Country and currency already come from the catalog and locale. |
| Brand line on cards | items 15 and 16 | cut | The product name already holds the brand. |
| "For you": contracts ending soon | item 13 | defer | Real household value, but it needs contract records, reminders and term-cost math. A product area of its own. |
| "For you": price drops | item 13 | defer | Needs price watches and prices that change (MVP 06 and live data). |
| "For you": saved deals | item 13 | defer | Needs a Save action and a store. After the product page. |
| "For you": savings so far | item 13 | cut | The app does not know what was bought, so the number would be a guess. |
| Starter card for an empty "For you" | item 13 | cut | An empty section is hidden, not filled. |
| "Why this pick" on the product page | item 16 | merge | Moves onto the compare tile, where the shopper's need is known. |
| Save, Track price and Compare actions | item 16 | defer | Need new data: saved deals and price watches. |
| Details as a dialog | item 1 | cut | Becomes the product page. One deep view. |
| Explore tab with filters | item 10 | defer | Waits until live sources fill more than one screen. |
| Model-written titles for catalog products | item 10 | cut | The product name is the fact and the chips give the gist. Model words are for outside offers only. |
| Live list of OpenRouter models | item 8 | cut | The allow-list in the config file keeps the developer in control, and the check proves each entry. |
| Model or assumption level per conversation | items 6 and 8 | cut | One shopper, one setting. |
| Conversation title written by the model | item 3 | cut | The first message is free and true. |
| Delete or rename a conversation | item 3 | defer | Deleting is a one-way door. Waits for the owner's yes. |
| Slider 1 to 5 in Settings | item 6 | cut | One control in one place. |
| "Demo model: add a key in .env" badge | item 5 | merge | A one-word "Demo" chip in the header. The developer hint lives in the README. |
| "Sample data" badge in the header | item 5 | merge | Moves onto every priced card, next to the number it qualifies. |
| Search API, Crawl4AI, Bright Data | item 10 | defer | Feeds and pages with structured data first. |
| Promise of trends and contracts on an onboarding slide | item 11 | cut | A slide promises only what works today. |

## Where the spec departs from the owner's words

Each row can be reversed. The owner decides (see Open Questions in `spec.md`).

| # | The owner said | The spec does | Why | To reverse |
|---|---|---|---|---|
| 1 | Select the model in the chat bar | A developer switch behind the API. Where it shows waits on UX 24; recommended is a Settings section that is off by default. | No shopper value, and the course task chosen in `intent.md` keeps developer settings out of the shopper's screens. | One client ticket puts it in the chat bar. |
| 2 | A click on a trend card sends it to the chat | A tap opens the item's page with its facts, suggested questions and the ask bar. The conversation starts with the first question. | The owner also said the shopper "might ask what is it about": the page answers that at once, without a model call. Looking around creates no empty conversations. | Client only: open the conversation at once with the `about` context of UX 11. |
| 3 | The app's own agent picks the trends, nothing comes from the builder | Code decides what is allowed and ranks it, and every number comes from code. The model is optional and budgeted: it may drop a candidate, set its household category and write its words. | A model that picks freely can favour clickbait and cannot be tested. Fixed steps are a pipeline, and saying so is honest. | UX 22 can give the model the final choice among allowed candidates. |
| 4 | Come up with pictures for the slides, realistic is fine | Drawn shapes of the real cards, plus Buddy through MVP 16. | True to the app, no licence question, ships without a design round. | Client only: swap the picture block of each slide. |
| 5 | Show the hot trends of today | The section is called "Worth a look today". | The app has no popularity data. "Trending" would claim it. | One string. |
| 6 | Set the assumption level in the input, like "Deep Think" | A control just above the input. | Streamlit's chat input cannot hold other controls. | A custom input component, later. |
| 7 | Assumption level (five steps today) | Two steps now. | Only two behave differently today. | MVP 09 adds the third. |
| 8 | Black Friday and household contracts on Home | Catalog picks now, live offers once the owner names sources, contracts later. | A live price must be read and checked by code, and contracts need term-cost math. | See Open Questions. |
| 9 | A bottom bar, like the references | None for now. | See item 14. | A ticket when a third destination exists. |
| 10 | Ask the name on the last slide | Ask it under the slides. | The slides move by themselves; a field that slides away while typing is a trap. | Client only. |

## Decided 2026-11-22 (owner delegated to lead and Fable)

The lead relayed that the owner handed the open items to the lead and the spec author. Each decision below was taken on merit and can be reversed by the owner. Three things were not decided away: remote writes, changes to the owner's hooks, skills and rule files, and the word that merges a branch.

### The spec's 13 Open Questions

| # | Question | Decision | Reason |
|---|---|---|---|
| 1 | Trend sources | Country: the catalog's (DE, EUR). An agent lists at most 5 candidates and waits for the owner's yes before the first request. It then gathers the evidence (robots.txt, what the terms page says, the probe of UX 17b) and proposes at most 3. Pictures stay off. A source goes live only on the owner's yes at the Door (`terms_ok`). UX 18 to 23 become ready-for-agent. | The owner allowed live fetching under the robots and terms rules; choosing sources that keep them is carrying that out. Accepting a site's terms stays the owner's. |
| 2 | Who picks | Code ranks. The model may drop and describe. Off by default. | Testable, the numbers stay safe, and the cost is opt-in. |
| 3 | A tap on a trend card | The item's page with the ask bar. | It answers "what is this?" without a model call, and looking around leaves no empty conversations. |
| 4 | Where the model control shows | A Settings section, shown only when `[developer] panel = true`. UX 24 becomes ready-for-agent. `intent.md` will say "a developer panel that is off by default". | No shopper value, and it keeps the course task "developer settings apart from the shopper's screens". |
| 5 | Claude CLI backend | Not in this submission. "Claude" comes through the allow-list (OpenRouter). UX 25 is parked. | It cannot run in tests or on a reviewer's machine, tool calls would be imitated, and the terms of a personal sign-in are the owner's to check. |
| 6 | Voice | Not in this submission. UX 26 is parked. | "Nice to have" in the owner's own words. It needs a provider, and audio leaving the machine is the owner's call. |
| 7 | Slide pictures | Drawn card shapes; Buddy through MVP 16. | True to the app, no licence question. |
| 8 | Bottom bar | None for now. | Two destinations. |
| 9 | Contracts | After this submission. | They need term-cost math and structured sources. |
| 10 | Name | Yes: optional, kept in the local app file only. | The owner asked for it, and it never leaves the machine. |
| 11 | Deleting a conversation | Later, with a confirm. Not in these tickets. | A one-way door. |
| 12 | Order | UX 01 to 07, then the graded MVP tickets, then UX 08 to 15, then the live chain UX 16 to 23. | Course requirements first. |
| 13 | ADR 0003 | Accept. | Three branches rely on it; UX 11 and UX 21 only add to it. |

Decided with them, for the mascot tickets that waited on a choice:

- MVP 16: slide 1 Found a deal, slide 2 Comparing, slide 3 Asking.
- MVP 17: Buddy stays above the grid, Greet then Idle, and never Oops for the optional section.
- MVP 18: the entry is the ask bar of UX 11. Nothing is said until the shopper asks. The icon is Idle, and Listening on focus.

### Helper notes (`merge-notes.md`)

| Note | Decision |
|---|---|
| C1: UX 21 is about 420 lines | One file, built as two changes: Part A (the page), then Part B (the API). Each stays under 400. |
| C2: UX 18 cannot give live cards | Agreed. UX 18 ends with sources proposed and fetching proven. The first live cards are UX 19 and 20. |
| C3: words cache in UX 22 | No new table. The words stay on the stored card and are reused from the latest set when the item and price match. Door stays none. |
| C4: no digits in model text against names like "WH-1000XM5" | The model never writes a digit. A name that needs one comes from the cleaned source title, by code; the model then writes the summary only. |
| C5: category and blocked content with the model step off | Keyword lists in the config file: the first matching household category wins, no match drops the item (`not_household`), a blocked word drops it (`blocked`). With the model step on, the model may place what the keywords missed. |
| C6: missing response shapes | `GET /trends/{id}` returns `{"card": …}`, 404 when unknown, 410 when ended. The other shapes stand as proposed in the tickets. Demo sentence: "Here is what I know about this offer." |
| C7: who owns the "Price seen" table | UX 19. |
| C8: proposed values | Taken: 20000 tokens per refresh, title 60 and summary 120 characters, and the drop reason names. The voice values wait with UX 26. |
| C9: `voice` in `/health` | Waits with UX 26. |
| C10: no reason for a missing CLI | Reasons `cli_missing` and `cli_not_signed_in` come with UX 25. |
| C11: `big_saving_share` for live scores | Confirmed: 0.15 and 50 are the defaults in `Settings` and in the shipped config on `feat/grumbles`. The score reads them. |
| C12: `tests/js/` only on `feat/grumbles` | Fine: every ticket builds on `feat/grumbles` landed. |
| A1: the Demo model cannot pass the check | Switching to the Demo model skips the check. It makes no outside call. |
| A2: the start model's id | As proposed: `[model] name`, or "demo". It shows as active even when it is not on the list. |
| A3: one model per turn | As proposed: a request reads the active model once and passes it to the graph. |
| A4: `panel` in `GET /models` | `GET /models` is always open and returns `panel`; `choices` is empty when the panel is off. Only `PUT /models/active` answers 403. |
| A5: Demo in the shipped allow-list | Agreed. |
| A6: empty text reply | New reason `no_text`. Probe 2 is skipped when probe 1 fails. |
| A7: the no-key check | Agreed as written. |
| A8, A9, A10, A11 | Agreed: `applied` means "used in the best total"; the id pattern; `benefit_id` on a breakdown step, reused by UX 12a; `create_app` takes `today_fn`. |
| A12: two tickets mark sample data | As the helper wrote: UX 02 marks the deal card and puts one line under a compare grid; UX 08 moves that line onto each tile, next to its number. |
| A13: `warn_chips` and `currency` on the product card | Agreed. Warning chips come first within the two-chip limit. |
| A14, A15 | Noted; nothing to change. |
| B1, B2: tickets 12 and 17 split; links | Kept as 12a, 12b, 17a and 17b. UX 18, 19 and 23 wait on 17a and 17b. |
| B3: a fourth discount mark | Taken: "open to anyone at <shop>". |
| B4: chip texts | Taken: "under the shop's list price" and "below the lowest price seen". The card's button reads "Details ›", like the compare tile. |
| B5, B6: the sample set and "stale" | The sample set is rebuilt on a request and is never stale. Only a live set can be, in every refresh mode. |
| B7: names the helper made up | Taken as written. |
| B8: the probe and `terms_ok` | Agreed: the probe obeys robots.txt and does not need `terms_ok`. It is how a source is judged first. |
| B9: swipe thresholds | Taken as the builder's defaults. |
| B10: ADR numbers | 0004 for model backends (UX 07); 0005 for live trend sources (UX 17a). |
| B11: Open Question 10 | Decided: yes. |

Tickets 12 and 17 were each split in two by a helper to stay under 400 lines: 12a and 12b, 17a and 17b. The other numbers stand, so the folder holds 28 files.

### The open-items list (for the lead)

| Item | Decision or status | Reason |
|---|---|---|
| O2 Review the UX spec | needs-owner: one word starts the build. Ready to read: this section, then the Ticket Map in `spec.md`. Recommended first slice: UX 01 to 07. | Nothing is built until the owner approves; the 13 questions no longer block the review. |
| O5 How the three branches end | Recommended: merge locally in order, `feat/first-demo`, then `feat/flow-screens`, then `feat/grumbles`, then branch the UX work from `main`. needs-owner for the word, and for any push. | They stack, so the order is forced. A local merge writes nothing remote, but only a push removes the risk of loss. |
| O6 Lesson L1 | flagged-for-later for the rule file. Already applied in substance: every UX ticket that changes a screen has a "Look at by eye" list. | A lesson rule is the owner's machinery. |
| O7 ADR 0003 | decided: accept, as it stands on `feat/grumbles` (with `status` and `none`). | Three branches rely on it; one-way replies fit Server-Sent Events. |
| O8 Run `file-issues.sh` | needs-owner. Suggested timing: after the branches land and the UX tickets are approved, so issue numbers match the files. | Filing issues is a remote write. |
| O12 Hook flag (guard V11) | flagged-for-later. The UX tickets do not need it: the script tests run through `uv run pytest -q`. | The guard is the owner's machinery. |
| O13 Refresh the app | closed: the owner ticked it. | Nothing left to do. |
| O14 Lessons P1 and P2 | flagged-for-later. Recommended when reviewed: yes to both, and fold P1 into L1 (same lesson, third time seen). | Lesson rules are the owner's machinery. |
| O15 Nice-to-haves and two choices | decided. N1 to N4: do all four as one small ticket (N2 together with the glossary terms of this spec). Badge: round **down** to whole euros and show it from 1.00 up. Big-saving thresholds stay at 15 % or 50. MVP 14 closes when `feat/grumbles` lands; MVP 15 is ready-for-agent for the badge change. | The pricing module never overstates a saving, so the badge should not either. Today a saving of 0.01 (Bose QC Ultra) plays "Saved" with "+€0". |

## Owner decisions already taken

- 2026-11-22: live trend fetching is allowed. The "live scraping" line under "Out of scope for now" in `intent.md` must change (listed in `spec.md`, Documents to change). What stays: public pages only, robots.txt and each site's terms, caching and limits, and never an invented price (ADR 0002).
- 2026-11-22: the mascot is Buddy, friendly in every state. Screens in this spec only pass a `MascotState` to the mascot module and never touch its drawing.
