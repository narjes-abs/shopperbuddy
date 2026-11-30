Status: ready-for-agent (tickets 01 to 24); parked (tickets 25 and 26). The Open Questions were answered on 2026-11-22, see `decisions.md`

# Spec: ShopperBuddy UX (getting around, Home, product page, trends, welcome, model switch)

Sources: the owner's notes in `docs/work/2026-11-22-ui-improvements/ideas.md` (four quotes, items 1 to 16), owner references 1, 2 and 3 (2026-11-22), `intent.md`, and the course brief (not in this repo; it wins on conflict). Vocabulary: `GLOSSARY.md`. Decisions: `docs/adr/`.

Builds on `.scratch/shopperbuddy-mvp/spec.md` and on branch `feat/grumbles` (the Buddy mascot module, the `status` and `none` stream events, `saving` on the deal card). What happened to each idea: `decisions.md`. Tickets: `issues/`. In this spec "UX 05" is a ticket of this folder and "MVP 09" a ticket of the MVP folder.

## Problem Statement

The assistant works, but the screens around it let the shopper down in six places.

- **Lost conversations.** A shopper who leaves a conversation cannot find it again. There is no back, no new chat and no list. The conversation is saved, but to the shopper it is gone.
- **An empty start.** The first screen holds a mascot, one line and two fixed starters. A shopper without a product in mind gets no reason to stay.
- **A thin deep view.** The Details pop-up shows the math of one shop. Other shops and the shopper's own discounts are hard to see, and asking about that product means typing its name again.
- **No welcome.** A first-time shopper gets no short explanation and is never greeted.
- **Controls in the wrong place.** How much the assistant asks is set in Settings, far from where the shopper types.
- **A model taken on trust.** The developer cannot check that a model works before relying on it, and cannot switch models without editing a file and restarting.

The owner's notes hold many more ideas than a household shopper needs. This spec keeps what helps, in small slices, and says why the rest waits or goes.

## Goals

| # | Goal | Checked by |
|---|---|---|
| G1 | No conversation is ever lost from the shopper's view. | API and client tests: after Back and New chat the old conversation is still listed and opens. |
| G2 | One start screen lets the shopper ask, continue or look around. | Client tests for content; a look at 420 px width. |
| G3 | Every number comes from the pricing module, or from a structured source field read by code, and carries its date. | Invariant tests: a card's amount equals the product endpoint's total; a live amount equals the source field. |
| G4 | Nothing is on screen without value. | Client tests: an empty section is absent; no rating, crossed-out price or countdown anywhere. |
| G5 | From a card to its facts in one tap; from the facts to a question in one tap. | Client tests. |
| G6 | The developer can check and switch models. The shopper never sees it unless it is turned on. | API tests with fake models. |
| G7 | Course requirements stay first. | Ticket order in Further Notes. |

## Personas and Top Jobs

- **Knows the product.** Has a model in mind. Wants the real total cost and the shop, fast. Comes back to check the price again.
- **Help me choose.** Has a need and a budget. Wants a short list and one pick.
- **Household saver.** Opens the app with no product in mind. Wants to see what is worth acting on today. Cares about recurring costs.
- **Developer and reviewer.** Runs the demo, checks and switches the model, reads why things were built this way.

| # | Job | Who | Served by | Where |
|---|---|---|---|---|
| 1 | Get the lowest total cost for a named product | Knows the product | Deal search (built); UX 10 | Conversation, product page |
| 2 | Narrow a need to a short list | Help me choose | Discovery (built); UX 08 | Conversation |
| 3 | Come back to an earlier answer | everyone | UX 01, 02, 03 | Home, All chats |
| 4 | See what is worth a look today | Household saver | UX 12a, 12b, 13; live in UX 16 to 23 | Home, product page, trend page |
| 5 | Ask about what is on screen | everyone | UX 11, UX 21 | Product page, trend page |
| 6 | Understand the app on first open | new shopper | UX 04, UX 15 | Onboarding, Home |
| 7 | Tell it how much to ask | everyone | UX 05 | Ask bar |
| 8 | Check and switch the model | developer | UX 06, UX 07 | Command line, API |

Not served yet: cutting recurring household costs (internet, mobile, energy, subscriptions). See Out of Scope.

## Solution

One start screen, one conversation screen and one deep view per item, all with the same skeleton: content on top, suggestion chips under it, the ask bar pinned at the bottom.

- **Home** greets the shopper, lists recent conversations, shows a few things worth a look today, and offers ready-made questions.
- **A conversation** has a back arrow, a title and a menu with New chat. Nothing is ever deleted by leaving.
- **The product page** replaces the Details pop-up: total cost, how it is made, every shop, the shopper's discounts, and an ask bar that starts a conversation about that product.
- **"Worth a look today"** is picked at run time: from the catalog first, then from live sources the owner names. A live price is shown only when code read it from structured data and checked it.
- **Onboarding** is three short slides with "Get started" always in reach, and an optional name.
- **The assumption mode** is set next to the ask bar.
- **The model** is checked by one command and switched from an allow-list. This is a developer control.

UI text says "chat" ("New chat", "All chats"); the spec and the code say "conversation" (`GLOSSARY.md`).

## Information Architecture

### Screens

| Screen | Answers the shopper's question | Reached from | Back goes to |
|---|---|---|---|
| Onboarding | "What is this, and why should I care?" | First open; "Show intro again" in Settings | No back; "Get started" opens Home |
| Home | "What can I do right now?" | Opening the app; Back; New chat | Top level |
| Conversation | "Is it working on my thing? What is the answer?" | Ask bar, chip, a "Continue" row, All chats | Home |
| Product page | "Can I trust this before I buy?" | Deal card, compare tile, trend card of a catalog product | Where the shopper came from |
| Trend page | "What is this offer, and where does it come from?" | Trend card of an outside offer | Home |
| All chats | "Where is that earlier answer?" | Home, conversation menu | Where the shopper came from |
| Settings (dialog) | "What does it know about me?" | Home avatar, conversation menu | Closes |

### Navigation rules

1. The view lives in the URL (`view`, `c`, `p`, `t`, `from`), so a reload and the browser's back button keep working. A link with only a known `c` still opens that conversation.
2. Every screen except Home has a back arrow at the top left. Back goes where the shopper came from (`from`), else Home.
3. New chat opens Home. It never asks "are you sure?", because nothing is deleted.
4. A conversation gets its id when its first message is sent, not when a screen opens. Looking around creates no empty conversations.
5. An unknown view, id or link opens Home. A product or offer that no longer exists says so and offers Back.
6. A dialog closes with its own close button.

### Bottom bar: recommendation

**No bottom bar now.** Reasons:

- There are two real destinations, Home and a conversation. The ask bar on Home and the back arrow in a conversation already join them.
- The ask bar owns the bottom edge. A bar there would take thumb space from the main action.
- The tabs the references show (Explore, Saved, Cart, Orders) would be empty or do not fit: no checkout, no saved deals yet.
- Streamlit has no bottom bar; a hand-made one breaks easily.

Add a bar when a third real destination exists (saved deals with price watches, or an Explore screen fed by live sources). Then: Home, Chat, Saved, shown on Home and All chats only.

### One skeleton

Home, a conversation, the product page and the trend page share one build: content, then a row of chips, then the ask bar. The shopper learns it once.

## User Stories

### Getting around

1. As a shopper, I want a back arrow on every screen I reached by going forward, so that I never feel stuck.
2. As a shopper, I want to start a new chat with one tap, so that a new question does not get mixed into an old one.
3. As a shopper, I want Back and New chat to delete nothing, so that I never lose an answer.
4. As a shopper, I want my recent conversations on Home, so that I can continue where I stopped.
5. As a shopper, I want each past conversation to show what it was about and its last result with the price date, so that I find the right one and can judge if it is still fresh.
6. As a shopper, I want a list of all my conversations, so that I can reopen an old one.
7. As a shopper, I want an old link to a conversation to keep working, so that a bookmark does not break.
8. As a shopper, I want a broken link to land on Home, so that I never see an error page.

### Starting

9. As a shopper, I want one start screen that says what the assistant does and lets me ask right away, so that I do not hunt for the chat.
10. As a shopper, I want ready-made questions built from what the assistant can really answer, so that every tap gives a result.
11. As a shopper, I want a chip to show the exact text it sends, so that nothing is asked in my name that I did not read.
12. As a shopper, I want the screen to show only sections that have content, so that I do not scroll past empty boxes.
13. As a shopper, I want the promise line only until I have used the app once, so that it does not repeat what I know.

### Asking

14. As a shopper, I want to set how much the assistant asks me right where I type, so that I can change it mid-conversation.
15. As a shopper, I want each choice explained in one line, so that I know what "Just pick" will do.
16. As a shopper, I want every choice to change what happens, so that the control is honest.
17. As a shopper, I want to be told what was assumed when a question was skipped, so that a wrong guess does not cost me money. (Delivered with MVP 09.)

### Looking at a product

18. As a shopper, I want a product drawn the same way wherever it appears, so that I learn the card once.
19. As a shopper, I want the reason a product made the short list on its card, so that I do not have to open it to trust it.
20. As a shopper, I want one page per product with the total cost, how it is made and every shop, so that I can check before I buy.
21. As a shopper, I want to see which discounts and deals were applied and which of them I hold, so that I know if a better total is possible for me.
22. As a shopper, I want the date on every price and a clear "sample data" mark, so that I know how far to trust it.
23. As a shopper, I want to ask about the product I am looking at without typing its name, so that I do not repeat myself.
24. As a shopper, I want suggested questions only when the assistant can answer them, so that I do not hit dead ends.
25. As a shopper, I want no star ratings, crossed-out prices, countdowns or stock warnings unless they come from a real, named source, so that nothing pushes me with made-up facts.

### Worth a look today

26. As a shopper without a product in mind, I want a few things worth a look today on Home, so that opening the app pays off.
27. As a shopper, I want each of them to say in money why it is there, so that I can judge it in a second.
28. As a shopper, I want them picked fresh by the app from data, not written by hand, so that they are not adverts.
29. As a shopper, I want them to follow my own discounts, so that the total is mine.
30. As a shopper, I want a tap to show the facts first and let me ask from there, so that I never have to ask "what is this?".
31. As a shopper, I want real offers from real shops once sources are set up, with the source and the time it was read, so that I can check it myself.
32. As a shopper, I want a real offer shown only when code read and checked its price, so that no price is ever made up.
33. As a shopper, I want an offer that has ended to disappear, so that I am not sent to a dead deal.
34. As a shopper, I want sample and real offers never mixed in one grid, so that I always know which I am looking at.
35. As a shopper, I want Home to open at once even when a refresh fails, so that a slow source never blocks me.
36. As a shopper, I want a picture on a card only when it may be shown, so that the app respects the shops it reads.

### Welcome

37. As a new shopper, I want three short slides that show what the assistant does, so that I know what to ask.
38. As a new shopper, I want "Get started" in reach from the first second, so that I am never held up.
39. As a new shopper, I want to swipe the slides myself and have them stop moving when I touch them, so that I read at my own pace.
40. As a shopper, I want to be asked for my name once, and be free to skip it, so that the greeting is mine without a sign-up.
41. As a shopper, I want my name kept on my own machine and out of what is sent to the model, so that my privacy is kept.
42. As a shopper, I want to see the intro again from Settings, so that I can read it a second time.

### Developer and reviewer

43. As the developer, I want one command that tells me whether a model answers and can call tools, so that I never build on a model that does not work.
44. As the developer, I want to switch between allowed models without a restart, so that I can compare them in a demo.
45. As the developer, I want a switch refused when the check fails, so that the app never runs on a broken model.
46. As the developer, I want the model controls out of the shopper's screens unless I turn them on, so that the shopper never sees developer settings.
47. As the developer, I want every limit and refresh time in the config file, so that I can tune cost and freshness without code.
48. As the developer, I want a report of each trend refresh (fetched, dropped and kept, with the reason), so that an empty grid can be explained.
49. As the developer, I want a probe that shows what a possible source exposes before I add it, so that sources are chosen on facts.
50. As the developer, I want every test to run without network, model keys or the Claude CLI, so that the suite stays fast and free.
51. As the reviewer, I want the trend refresh (a pipeline) and the chat (an agent) clearly told apart, so that I can see the developer knows when to use which.

### Later

52. As a shopper, I want to speak my question, so that I do not have to type on a phone. (UX 26.)

## Screen Requirements

Each screen lists what it shows from top to bottom, what it leaves out, and its states.

### Onboarding (UX 15)

- Shows: a carousel of three slides (picture, headline with one word in a pill, one line of text, page dots); under it, fixed and always visible: the name field "What should I call you? (optional)" and the button "Get started".
- Slides, each promising only what works today:

| # | Headline (pill word in brackets) | Line | Picture |
|---|---|---|---|
| 1 | Know the real [total] | Price, delivery and your own discounts, added up for every shop. | The shape of a deal card, drawn without numbers |
| 2 | Choose without the [stress] | Say what you need. Get a short list that fits, with the best pick marked. | The shape of two product cards, one marked "Best fit" |
| 3 | Tell me [once] | I remember your discounts and ask only when it changes your total. | The discount choices the profile offers, as chips |

- Behaviour: the slides advance every 5 seconds; a swipe moves both ways; touching or focusing pauses; with reduced motion nothing moves by itself.
- Leaves out: a Skip button (Get started is always there), any number, any photo of a product, any promise of trends or contracts.
- The mascot badge on each slide belongs to MVP 16; this screen leaves the slot.
- States: shown when the profile says the intro was not seen. When the API is down, the error screen shows instead.

### Home (UX 01, 04, 05, 13, 14)

1. Header: the avatar (the first letter of the name, or a plain person mark) opens Settings. "All chats" shows once a conversation exists.
2. Buddy (Greet, then Idle) and the headline: "Hi <name>," when a name is set, then "What are you shopping for today?".
3. The promise line "I find the real total cost: price, delivery, fees, your discounts.", only until the first conversation exists.
4. "Continue": up to 3 recent conversations. Each row: the title, the last result ("Sony WH-1000XM5 · €268.99 at AudioHub · price from 20 Nov"), and how long ago.
5. "Worth a look today": up to 6 trend cards, two columns at phone width. A "Sample data" mark sits on the section title when the cards come from the sample catalog. "Updated 9 h ago" shows only when the set is stale.
6. Suggestion chips: up to 4, each showing the text it sends.
7. The ask bar: the assumption mode, then the input "Ask anything".

- Leaves out: any section without content (4, 5 and 6 are hidden when empty), a bell, a wand, action tiles, a bottom bar, a banner carousel.
- States: the first open shows 2, 3, 6 and 7 and, when cards pass the rules, 5. A failed trends call hides section 5 and nothing else; Buddy does not show Oops for a missing optional section.

### Conversation (UX 02, 05, 11)

1. Header: back arrow; title pill with Buddy, "ShopperBuddy" and a one-word "Demo" chip when the Demo model answers; a menu with New chat, All chats and Settings.
2. "About: <name>" when the conversation was started from a product or an offer. It links back to that page.
3. Messages and result cards, as built. A priced card carries its own "sample data" mark.
4. The ask bar: the assumption mode, then the input.

- Leaves out: the long "add a key in .env" badge (a developer hint; it lives in the README), a gear on its own, chips after the first message.
- States: thinking, searching, answering and failing are shown by the text, the cards and Buddy, as built.

### Product page (UX 09, 10, 11)

1. Back arrow, then the picture tile (tint and category icon), the name and the category.
2. The total cost, large, with the shop, the arrival day, "price from <date>" and "sample data".
3. "Go to <shop>".
4. "How the total is made": the breakdown lines from the pricing module, ending in the total.
5. "All shops": every shop, cheapest total first, each with total, price, delivery, arrival day and price date. The best is marked.
6. "Discounts and deals": each one that applies at a shop selling the product, marked "applied", "you hold this", "not yours yet" (with a way to add it in Settings) or "open to anyone at <shop>" (a deal at another shop than the best).
7. Suggested questions (only those the app can answer now), then the ask bar "Ask about <name>".

- Leaves out: star ratings, a crossed-out price, a percent badge, stock, colour choices, a brand line (the name holds the brand), "why it fits" (it is on the compare tile, where the need is known), Save and Track price (later).
- The page shows today's totals for today's profile. A card in a conversation stays as it was found, with its date.
- States: an unknown product says "Not in the catalog" and offers Back.

### Trend page (UX 21)

1. Back arrow, the picture (the source's image when allowed, else a tinted tile), the title.
2. The amount with its label: "total cost" when delivery is known, else "price, delivery not included".
3. The shop, "found <date and time>", the end date when the source gives one.
4. The saving and what it is measured against, for example "€50.00 under the shop's list price".
5. "See it at <shop>" and "Spotted on <source>".
6. Suggested questions and the ask bar "Ask about this offer".

- Leaves out: any fact the source did not give in structured form.
- States: an offer that has ended says "This offer has ended." and offers Back.

### All chats (UX 03)

- Shows: back arrow, "New chat", then up to 50 conversations, newest first, drawn like the "Continue" rows.
- States: with no conversation, one line: "No chats yet. Ask anything to start one." (MVP 19 adds Buddy.)
- Leaves out: delete and rename (see Out of Scope).

### Settings (UX 05, 14, 15, 24)

- Shows: "Your name"; remembered discounts with Forget, and "Add a discount" (as built); country and currency (as built); "Show intro again"; one line "Demo: scripted answers on sample data" when the Demo model answers.
- Leaves out: the assumption slider (the mode is set at the ask bar, in one place only).
- The model controls appear here only when `[developer] panel = true` (UX 24).

### When something fails

- API not reachable: the friendly error and Buddy (Oops), as built. No onboarding, no Home.
- A failed optional call (trends, suggestions, conversation list): that section is hidden. The ask bar always works.

## Content Rules

What the app never shows, on any screen:

1. No star rating or review count without a real, named source.
2. No crossed-out "was" price. A saving is stated in money and against something named: the next shop, the shop's own list price, or the lowest price the app itself has seen.
3. No percent-off badge.
4. No countdown, stock warning or "x% claimed". An end date shows as a date, and only when the data has one.
5. No "you saved so far" total: the app does not know what was bought.
6. No picture that is not the thing itself. A tinted tile with the category icon stands in until a source allows its image.
7. Every amount carries its label, the shop and the date. Sample data is marked next to the number.
8. Text written by the model holds no digit, currency sign, percent sign or link. Code checks it. A name that needs a digit ("WH-1000XM5") comes from the source, by code.
9. A suggested question shows only when the app can answer it from data it holds.

## Data Shapes

Money is a string with two decimals; dates are ISO strings; one currency per catalog. Additions only: nothing existing changes shape.

### Shopper profile (UX 14)

```
display_name     string, 1 to 40 characters, or null   # greeting only; never sent to the model, never logged
onboarding_seen  bool, default false
```

Existing fields stay: `assumption_level`, `held_benefit_ids`, `benefits_answered`, and the read-only `available_benefits`, `country`, `currency`.

### History list (UX 01, 11)

`GET /conversations?limit=20` (1 to 50), newest first:

```
{"conversations": [{
  "id": "…",
  "title": "Best price for Sony WH-1000XM5",       # first shopper message, at most 60 characters
  "updated_at": "2026-11-22T17:03:11Z",
  "last_result": {"type": "deal", "product_name": "Sony WH-1000XM5", "total_cost": "268.99",
                  "currency": "EUR", "shop": "AudioHub", "found_on": "2026-11-20"} | null,
  "about": {"kind": "product" | "trend", "id": "…", "name": "…"} | null
}]}
```

For a compare card, `last_result` holds the best fit. A turn without a card keeps the earlier `last_result`.

### Product card (UX 08, 13)

One drawing for the compare tile and the trend card. It needs these fields, whatever the card's own JSON is called:

```
picture       {icon, tint} or {image}
badge         "Best fit" | null
title         product name or offer title
chips         at most 2, warning chips first
warn_chips    chips drawn as a warning ("Over budget"); they count toward the 2
note          one line: the reason it is on the list (compare tile only)
amount        string
currency      string
amount_label  "total_cost" (incl. delivery) | "offer_price" (delivery not included)
shop          string
found_on      date
sample        bool
```

### Product page (UX 09, 11)

`GET /products/{id}`:

```
{"product": {id, name, category, icon, tint},
 "deal": <the deal card as built: best, breakdown, runner_up, others, chips, saving, big_saving,
          unconfirmed_stacking, shops_checked, currency, sample>,
 "offers": [{"shop", "url", "price", "shipping", "total_cost", "arrives_on", "found_on", "is_best"}],
 "benefits": [{"id", "name", "kind": "deal" | "shop_benefit", "shop", "held": bool | null, "applied": bool}],
 "prompts": [{"id", "label", "text"}]}
```

`offers` is sorted by total cost. `held` is null for a deal (open to anyone). Unknown id: 404.

### Trend card (UX 12b, 19)

`GET /trends`:

```
{"cards": [<trend card>], "source": "sample" | "live", "built_at": "…", "stale": false}

trend card:
{"id": "sample:sennheiser-momentum-4",
 "kind": "product" | "offer",
 "title": "Sennheiser Momentum 4",
 "summary": null,                                  # outside offers only, written by the model (UX 22)
 "picture": {"icon": "🎧", "tint": 3, "image": null},
 "category": "headphones",
 "amount": "238.99", "amount_label": "total_cost", "currency": "EUR",
 "shop": "AudioHub", "found_on": "2026-11-20", "ends_on": null, "expires_at": "…",
 "reasons": [{"kind": "saving", "amount": "30.01", "against": "next_shop"},
             {"kind": "deal", "name": "BLACKWEEK"}],
 "score": {"total": "0.60", "saving": "0.74", "time": "0.00", "featured": "1.00", "trust": "1.00"},
 "target": {"kind": "product" | "trend", "id": "…"},
 "source": {"id": "sample", "name": "Sample catalog", "url": null, "fetched_at": null},
 "sample": true}
```

Reason kinds: `saving` (`against`: `next_shop`, `list_price` or `lowest_seen`), `deal` (name), `your_benefit` (name), `ends` (date). The client turns reasons into at most two chips. A client that meets a `kind` it does not know still draws the card from the shared fields.

`GET /trends/{id}` answers `{"card": <trend card>}`, 404 for an unknown id and 410 for an offer that has ended.

### Starting a conversation about something (UX 11, 21)

`POST /conversations/{id}/messages` takes an optional `about` on the first message:

```
{"text": "Is it good for flights?", "about": {"kind": "product", "id": "sony-wh1000xm5"}}
```

The server loads the item by id. The client never sends the item's text, so a shopper cannot change the facts. The model is told which item it is, never its numbers; prices still come from tools.

### Suggestion chips (UX 04)

`GET /suggestions`: `{"suggestions": [{"id", "label", "text"}]}`, at most 4, built from the catalog at run time. `label` equals `text`.

### Models (UX 06, 07)

```
GET /models         {"active": {"id", "label", "backend"}, "choices": [{"id", "label", "backend"}], "panel": bool}
PUT /models/active  {"id": "…"}  ->  {"active": …, "check": <check result>}
check result        {"ok": bool, "text_ok": bool, "tools_ok": bool, "latency_ms": int, "reason": "…"}
```

## Model Backend Switch

### Backends

| Backend | Where the model runs | Needs | Tool calls | State |
|---|---|---|---|---|
| Demo model | Inside the API, scripted | Nothing | Fixed rules | Built |
| OpenRouter | OpenRouter, through the OpenAI-compatible client | `OPENROUTER_API_KEY` in `.env` | Native | Built. UX 07 adds an allow-list, which may name models of several providers, a Claude model among them |
| Claude CLI | The developer's machine, through the signed-in CLI | The CLI installed and signed in | Asked for as strict JSON and turned into tool calls, so LangGraph still runs the tools | UX 25, waits for the owner |

The default stays as today: the model named in the config file when a key is set, else the Demo model.

### Check it works first (UX 06)

A model is usable by ShopperBuddy only if it passes two probes:

1. **Text.** "Reply with the single word ok." A non-empty reply passes.
2. **Tool call.** One tool `ping` is offered and the model is asked to call it. A tool call named `ping` passes. A model that cannot call tools would never search, so it fails here.

The result names one reason: `ok`, `no_key`, `unauthorized`, `no_credit`, `unknown_model`, `rate_limited`, `timeout`, `no_text`, `no_tool_call`, `error`. The second probe is skipped when the first fails.

- By hand: `uv run python -m shopperbuddy.model_check` prints one line per probe and `PASS` or `FAIL: <reason>`, and exits 0 or 1. It never prints a key. Run it before relying on a model and before the live-model suite of MVP 12.
- Cost: two small model calls, 15 seconds each at most. It runs only when asked, never in the default test suite.

### Switching (UX 07)

1. The config file holds the allow-list (`[[model.choices]]`: id, label, backend).
2. `PUT /models/active` builds the chosen model, runs the check, and switches only when it passes. A failed check answers 409 with the reason; the current model stays.
3. The switch lasts until the API restarts. The config file sets the default.
4. A turn uses the model it started with. A conversation carries on across a switch, because its history does not depend on the model.
5. `PUT /models/active` answers 403 unless `[developer] panel = true`. `GET /models` is always open; its `choices` are empty when the panel is off.
6. Switching to the Demo model skips the check: it makes no outside call.

### What the shopper sees

Nothing, except the one-word "Demo" chip when the Demo model answers. The model does not do the price math, so a bigger model does not find a lower price. That is why the picker is not a shopper control. The developer's control is a Settings section that shows only when the panel is on (UX 24).

## Trending Strategy

### What the shopper sees

A section "Worth a look today" on Home: up to 6 cards, each with a picture, a title, at most two chips that say in money why it is there, one amount with its label, the shop and the date. A tap opens the item's page; from there one tap asks a question.

The name is "Worth a look today", not "Trending": the app has no popularity data, and the word would claim it.

### Who decides what

| Decision | Decided by | Why |
|---|---|---|
| Which candidates exist | The sources: the catalog, and the feeds and pages named in the config file | Nothing is hand-written |
| Whether a candidate may be shown (the gate) | Code | A rule a test can prove |
| Every number: price, saving, total | Code, from the pricing module or a structured source field | ADR 0002 |
| The order and the cut (score, floor, limits) | Code, with weights in the config file | Can be explained and tuned |
| Dropping a weak candidate, its household category, its title and summary | The model, when turned on (UX 22); code otherwise | Judgement and wording are what a model is good at |
| Adding a candidate or changing a fact | Nobody | The model may remove and describe; it may not add or count |

The refresh is a pipeline with one model step: its steps are fixed. The chat is the agent: its next step depends on what it finds. `intent.md` section 7 draws the same line.

### Sources

| Source | Kind | Trust | State |
|---|---|---|---|
| Sample catalog | Products and offers shipped with the app, totals from the pricing module | 1.0 | UX 12b |
| A shop's or provider's page | HTML with schema.org offer data | 1.0 | UX 20 |
| A deal feed, price checked on the shop's page | RSS or Atom, then the page | 0.8 | UX 19, 20 |
| A feed with its own structured price fields | RSS or Atom with product fields | 0.6 | UX 19 |

Reading order, as in `intent.md`: an official API or feed first, then a plain page. Crawl4AI and Bright Data stay out of this spec.

### Rules for fetching (UX 17a, 17b)

These live in code, not in a prompt.

1. A source is fetched only when the config file says `terms_ok = true`. The owner sets it after reading that site's terms. The one exception is the probe (UX 17b), run for a candidate the owner agreed to look at: two requests at most, robots.txt obeyed, nothing stored.
2. `robots.txt` is read per host and obeyed. No file (404) means allowed; a file that cannot be read means the host is skipped for that run.
3. Public pages only: `https`, GET, no login, no cookies, no forms. A redirect is followed only to a host on the source's list.
4. One request per 2 seconds per host. A generic user agent from the config file; no personal data in any request.
5. A site that answers 403 or 429 is left alone for that run. Three failed runs pause the source until the developer turns it back on.
6. Fetching happens in the refresh, never when a page loads.

### Numbers from outside sources

- A live card shows a price only when code read it from a structured field (a feed's product fields, a page's schema.org offer) and checked it: a positive amount, the shopper's currency, not expired, not out of stock. **No verified price, no card.**
- A saving needs a reference read the same way: the shop's own list price, or later the lowest price the app itself has seen. **No reference, no card**: without one, nobody can say it is a deal.
- The amount is labelled "price, delivery not included" unless the delivery cost is known. Then the pricing module makes a total cost.
- All arithmetic is done in pricing code. The model never reads, extracts or writes a number.

### Gate, score and limits

A candidate must pass the gate, then the best scores are shown.

**Gate** (all must hold):

1. A verified amount (above), in the shopper's country and currency.
2. Not ended.
3. A real saving: at least `min_saving_amount` (10.00) or at least `min_saving_share` (5 %) of the reference.
4. For outside offers: a household category, and not adult, gambling or financial-risk content. Both come from keyword lists in the config file; with the model step on, the model may place what the keywords missed.
5. Not a duplicate (same product code, or same shop and title): the more trusted, then the cheaper, stays.

**Score** = trust × (0.60 × saving + 0.25 × time + 0.15 × featured), each part between 0 and 1:

| Part | Measured by |
|---|---|
| saving | The larger of share ÷ `big_saving_share` and amount ÷ `big_saving_amount` (the thresholds already in `[pricing]`), capped at 1 |
| time | 1 when it ends within 3 days, 0.5 within 7 days, else 0 |
| featured | 1 when a public deal is part of the total (catalog), or the item comes from a deal feed |
| trust | The source's value from the table above |

**Limits:** a floor of 0.30; at most 6 cards; at most 2 per category (the product category for catalog cards, the household category for outside offers); order by score, then saving amount, then title. Fewer good cards beat a full grid of weak ones.

**One kind per set.** When at least one live card passes, the set holds live cards only. Otherwise it is the sample set, marked "Sample data".

Worked on the sample catalog (checked against the pricing module): a fresh profile gets Sennheiser Momentum 4 (saving 30.01, score 0.60), Sony WH-1000XM5 (21.00, 0.44) and Lenovo Yoga Slim 7 (30.00, 0.36). Bose QC Ultra is left out: its best shop beats the next by 0.01. With the student discount held, Bose comes in (39.99) and Sony drops out (9.99).

### Caching and limits

| Layer | What is kept | Refresh or time to live | Limit | When it fails |
|---|---|---|---|---|
| Trend set | The picked cards, the build time, the run report (app SQLite) | Every 8 hours (config, 6 to 12), and at API start when older. The sample set is also rebuilt when the held discounts or the day change | 6 cards on Home, 2 per category, 24 kept per set, the last 5 sets kept | The last good set stays and is marked stale |
| One card | `expires_at`: the earlier of its end date and the build time plus 24 hours | Checked at every request | Never served after it, even stale or offline | Fewer cards; none hides the section |
| Feed read | The feed body per URL | 6 hours | 40 newest items per feed, 10 feeds per run | The source is skipped for that run |
| Page read | The page body per URL | 6 hours | 60 fetches per run; 1 MB per body; 10 seconds; 1 request per 2 seconds per host; 3 redirects | The candidate is dropped |
| robots.txt | The file per host | 24 hours | One read per host per day | The host is skipped for that run |
| Source health | Failures per source | Per run | 3 failures skip it for the run; 3 failed runs pause it | Shown in the run report |
| Price seen | One price per item per day | Kept 90 days | One row per item per day | Not used |
| Images | One file per image URL | 7 days | Only when the source allows; 500 KB each (larger is not used); 200 MB in all, oldest out first; JPEG, PNG or WebP | The tinted tile |
| Model words | Title, summary and category, kept on the stored card | Reused from the latest set while the item and its price match | Off by default; 30 calls and 20000 tokens per refresh; 10 items per call; title 60 and summary 120 characters | The cleaned source title |
| Refresh run | Nothing | By timer or by command, never on a page load | 120 seconds; one run at a time | The last good set stays |
| Item in a conversation | Read from the store by id at the first message | None | One item per conversation; the client never sends item text | 422 for an unknown or ended id |
| Suggestion chips | Nothing: built per request from the catalog | None | 4 chips, 40 characters each | No chips; the ask bar works |
| Conversation list | Index table (app SQLite) | Written at each turn | 3 on Home, 20 per request, 50 at most; title 60 characters | The section is hidden |
| Product page | Nothing: built per request from the catalog and the profile | None | None | "Not in the catalog" |
| Model check | Nothing | At each switch, and on demand | 2 calls, 15 seconds each | The switch is refused |
| Client | No copy of prices or cards in the client | None | None | Two copies of one total would disagree |

Home always gets the last stored set at once; a refresh replaces it when it is done (stale-while-revalidate).

### What this version does not deliver

- **Household contracts** (internet, mobile, energy, subscriptions with a monthly price). They need term-cost math in the pricing module and sources that give contract terms in structured form.
- **Real offers before a source is turned on.** UX 18 proposes sources; each goes live on the owner's yes. Until then the grid shows catalog picks.
- **A full grid.** Under "no verified price, no card" and "no reference, no card", the live grid may hold few cards or none at first. The run report says why.
- **Popularity.** Nothing here knows what other people look at.

## Implementation Decisions

### Modules

- **Views** (client): one function turns the URL into a view; one render function per screen. No page stack is kept anywhere else.
- **Conversation index** (API): a small table next to the profile, written at each turn, filled once from the threads file for conversations that already exist.
- **Product card** (client): one function draws the card from the fields under Data Shapes.
- **Product detail** (API): built from the catalog, the profile and the pricing module per request.
- **Trend picker** (API, deep module): candidates and rules in, cards out. Pure, tested directly. Source adapters turn a catalog, a feed or a page into candidates.
- **Trend store and refresh** (API): keeps sets, serves the last good one, refreshes by timer or command.
- **Polite fetcher** (API): the only code that touches an outside site. Holds every fetching rule.
- **Model registry and model check** (API): the allow-list, the active model, the two probes.
- **Mascot**: unchanged. Screens pass a `MascotState` and nothing else.

### API additions

| Method and path | Ticket | Note |
|---|---|---|
| `GET /conversations` | UX 01 | New |
| `GET /suggestions` | UX 04 | New |
| `GET /models`, `PUT /models/active`; `/health` gains `model_id` | UX 07 | New; the switch answers 403 unless the developer panel is on |
| `GET /products/{id}` | UX 09; `prompts` filled in UX 11 | New |
| `POST /conversations/{id}/messages` gains `about`; `GET /conversations/{id}` gains `about` | UX 11; kind `trend` in UX 21 | Added fields |
| `GET /trends` | UX 12b; stored sets in UX 16; live cards in UX 19 | New |
| `GET /profile`, `PUT /profile` gain `display_name`, `onboarding_seen` | UX 14 | Added fields |
| `GET /trends/{id}`; result card type `offer` | UX 19, UX 21 | New |
| `GET /trends/{id}/image` | UX 23 | New |
| `POST /transcribe` | UX 26 | New, waits for the owner |

A public API change and a schema change are one-way-door classes in `.claude/rules/flow-project.md`. Each such ticket carries a "Door" line and stops for the owner's yes.

### Config additions

`[[model.choices]]`, `[model] check_timeout_s`, `[developer] panel`, `[trends]` (limits, weights, floor, refresh, user agent, household categories) and `[[trends.sources]]` (id, kind, url, country, trust, `terms_ok`, `images_ok`, allowed link hosts).

Every new field of `Settings` has a default, so the hand-built `Settings` in `tests/conftest.py` and `tests/test_api.py` keep working. `trends.refresh` defaults to "off" in code; the shipped config file turns it on.

### Documents to change

This spec does not write these files. The ticket named makes the change, on the owner's yes.

| Document | Change | Ticket |
|---|---|---|
| `intent.md`, section 9, "Out of scope for now" | Take "live scraping" out for trend sources (owner's yes, 2026-11-22). Keep: public pages only, no logins, each site's terms and robots.txt | UX 17a |
| `intent.md`, section 9, "Later: live data sources" | Feeds and pages with structured data are now in scope; Crawl4AI and Bright Data stay later | UX 17a |
| ADR 0002 | Extend to outside numbers: read by code from structured fields, shown with source and date, arithmetic in pricing code, never extracted or written by the model. Recorded in the new ADR 0005 on live trend sources | UX 17a |
| New ADR 0004: model backends and the switch | Allow-list in the config file, check before switch, kept in memory | UX 07 |
| `intent.md`, section 9, optional tasks ("no in-app developer screen") | Becomes "a developer panel that is off by default" | UX 24 |
| ADR 0003 | Accepted on 2026-11-22: its status line changes. Then `about` on a message and in the history, and the result card type `offer` | By the lead; UX 11, UX 21 |
| `GLOSSARY.md` | The terms proposed below | With the first ticket that uses each |
| `README.md` | API table; "Check the model"; "Live trend sources" | Each API ticket |
| MVP 16, 17, 18 | Their "Blocked by" lines point at tickets that now exist: UX 15, UX 13, UX 10 and 11. Their open choices were decided on 2026-11-22 (`decisions.md`) | By the owner or lead |
| MVP 15 | The badge rounds down to whole euros and shows from 1.00 up (decided 2026-11-22) | By the owner or lead |
| MVP 09 | Two more acceptance lines: the third assumption step, and the card saying what was assumed | By the owner or lead |
| `docs/skill-history.md` | One row for this spec | By the owner or lead |

## Testing Decisions

Good tests check what a client can see. They do not break when the code inside changes shape.

- **Seam 1, the HTTP API** (exists): `TestClient` with the Demo model or a scripted fake model and the sample catalog. New endpoints are tested here.
- **Seam 2, the pricing module** (exists): any new number (the saving part of a score, a saving against a list price) is computed there and tested directly.
- **Seam 3, the client** (exists): Streamlit `AppTest` against a live test API. It checks text, buttons and URL values. It cannot check layout, sticky rows, timers or swipes.
- **Seam 4, pure functions** (new): the view router, the trend picker, the chip builder, the product card. Inputs in, value out.
- **Seam 5, clocks** (new): the trend store and the conversation index take the time as an argument, like `today_fn` in the tools.
- **Seam 6, the outside world** (new): the polite fetcher takes its transport; tests give it `httpx.MockTransport` and files recorded under `tests/fixtures/`. No test touches the network.
- **Seam 7, models** (exists, extended): the model check, the registry and the trend words take a chat model; tests pass `ScriptedChatModel`. No test calls a real model or the Claude CLI. Live checks are opt-in, with MVP 12.
- **Seam 8, script logic** (exists): timer and swipe logic sits in a small JavaScript module tested with `node --test` under `tests/js/`, which `uv run pytest -q` already runs.
- **By eye, not acceptance:** each ticket that changes a screen lists what to look at, at 420 px width, light and dark. Layout defects have passed every test twice in this project (`docs/agents/lessons-seen.md`).

Every acceptance line in a ticket is a test or a command. `uv run pytest -q` and `uv run mypy` pass at the end of each ticket.

## Out of Scope

| What | Why |
|---|---|
| A bottom bar | Two destinations; see Information Architecture |
| Household contracts and subscriptions with monthly prices | Need term-cost math and structured sources; a product area of its own |
| Saved deals, price watches, price-drop notes, a bell | Need new data and prices that change (MVP 06, live data) |
| "You saved so far" | The app does not know what was bought |
| Photo input, attachments | Need a model that reads pictures and product matching |
| Ratings and reviews | No real source |
| Deleting or renaming a conversation | Deleting is a one-way door; needs the owner's yes |
| An Explore screen with filters | Waits until live sources fill more than one screen |
| Search-API discovery of sources, Crawl4AI, Bright Data | Feeds and pages with structured data first; a paid service is the owner's call |
| A model picker for every shopper | No shopper value; see Model Backend Switch |
| A custom input component | Would leave the "front-end library used well" story of the course |
| Login, several shoppers | As in the MVP spec |

## Open Questions

All thirteen were answered on 2026-11-22. The owner handed them to the lead and the spec author; the reasons are in `decisions.md`, and the owner can reverse any of them.

1. **Trend sources.** Answered: the catalog's country. An agent lists candidates and, after the owner's yes, gathers the evidence and proposes at most three; pictures stay off; a source goes live only on a second yes at the Door (UX 18).
2. **Who picks.** Answered: code ranks; the model may drop and describe; off by default (UX 22).
3. **A tap on a trend card.** Answered: the item's page with the ask bar.
4. **Where the model control shows.** Answered: a Settings section, only when the developer panel is on (UX 24).
5. **Claude CLI backend.** Answered: not in this submission. A Claude model can be named in the allow-list through OpenRouter. UX 25 is parked.
6. **Voice.** Answered: not in this submission. UX 26 is parked.
7. **Pictures.** Answered: drawn card shapes, with Buddy through MVP 16.
8. **Bottom bar.** Answered: none for now.
9. **Contracts.** Answered: after this submission.
10. **Name.** Answered: yes, optional, in the local app file only.
11. **Deleting a conversation.** Answered: later, with a confirm.
12. **Order.** Answered: UX 01 to 07, then the graded MVP tickets, then UX 08 to 15, then UX 16 to 23.
13. **ADR 0003.** Answered: accept.

Still the owner's, and not decided for them: the word that starts the build, the two yeses of UX 18 (which sites to look at, which source to turn on), any push, and, if UX 25 or UX 26 are reopened, the terms of a personal sign-in and whether audio may leave the machine.

## Proposed Glossary Terms

For `GLOSSARY.md`, when the first ticket uses each.

- **Home**: the start screen, with the greeting, recent conversations, trend cards, suggestion chips and the ask bar. _Avoid_: Dashboard, landing page.
- **Ask bar**: the message input pinned at the bottom of Home, a conversation, a product page and a trend page. _Avoid_: Search box, prompt.
- **Suggestion chip**: a ready-made message built at run time; a tap sends exactly its text. _Avoid_: Starter, quick reply.
- **Product card**: the shared drawing of one product or offer with one amount. _Avoid_: Tile (in product text), listing.
- **Product page**: the deep view of one catalog product. _Avoid_: Details dialog, detail screen.
- **Trend card**: a card on Home for one product or outside offer the app judged worth a household's look today, picked at run time. _Avoid_: Promo, banner, advert.
- **Trend set**: the cards one refresh produced, with their build time.
- **Trend source**: where trend candidates come from: the sample catalog, or a feed or page named in the config file.
- **Outside offer**: an offer read from a trend source for a product that is not in the catalog.
- **Assumption mode**: the steps of the assumption level a shopper picks from ("Balanced", "Just pick").
- **Display name**: what the shopper asked to be called. _Avoid_: Username, account name.
- **Onboarding**: the slides shown once before Home.
- **Model backend**: where the language model runs: the Demo model, OpenRouter, later the Claude CLI.
- **Model check**: the two probes that show a model can be used.

## Further Notes

- **Order.** Ticket numbers give the recommended order; only "Blocked by" lines are hard. Suggested against the MVP: UX 01 to 05 (getting around, Home, the assumption mode), then UX 06 and 07 (they feed MVP 12 and add "the user can pick the model" and "multi-model support" from the course brief), then the graded MVP tickets, then UX 08 to 15, then the live chain UX 16 to 23.
- **A cut line for the course.** UX 01 to 07 are small and make the required "intuitive interface" visible. Everything after them is extra until the MVP's chosen optional tasks are done.
- **A possible extra hard task.** Once live sources run and the assistant can read an offer through a tool (UX 21), the app "integrates with external data sources" in the sense of the course brief.
- **Links to mascot tickets.** UX 15 unblocks MVP 16. UX 13 unblocks MVP 17. UX 10 and 11 unblock MVP 18. UX 03 gives MVP 19 its empty list screen.
- **Links to MVP tickets.** MVP 06 (price history) unlocks the question "Is this cheaper than usual?" and end dates in the catalog. MVP 09 adds the third assumption step. MVP 10 covers the name in logs and fetched text as untrusted data. MVP 11 gives the new tool its switch. MVP 12 runs after the model check. MVP 13 picks up the README parts.
- **Streamlit 1.67 (installed, checked).** `st.chat_input(accept_audio=True)` gives a microphone inside the input. `st.popover`, `st.pills`, `st.container(horizontal=True)` and `st.html(..., unsafe_allow_javascript=True)` exist. The private `st._bottom` is not to be used.
- **Why no end date on the sample deal.** An end date must also end the deal in the pricing module, and the test API uses the real date. That belongs with MVP 06 and a clock the tests can set.

## Ticket Map

Twenty-eight files in `issues/`, named `NN-slug.md`. Tickets 12 and 17 are each cut in two (a and b) to stay under 400 lines. Numbers give the recommended order; only "Blocked by" is hard. No ready ticket waits on a parked one.

| # | Slug | Builds | Blocked by | Status | Door |
|---|---|---|---|---|---|
| 01 | `conversations-index-and-continue` | Conversation index, `GET /conversations`, "Continue" on Home | none | ready-for-agent | API, schema |
| 02 | `views-back-and-new-chat` | Views in the URL, conversation header with Back and New chat, the two badge moves | 01 | ready-for-agent | none |
| 03 | `all-chats-page` | The list of all conversations | 02 | ready-for-agent | none |
| 04 | `home-start-screen` | Home layout, `GET /suggestions`, chips | 02 | ready-for-agent | API |
| 05 | `assumption-mode-in-chat-bar` | Two-step mode at the ask bar; the slider leaves Settings | 02 | ready-for-agent | none |
| 06 | `model-check` | The two probes and the command | none | ready-for-agent | none |
| 07 | `model-allow-list-and-switch` | Allow-list, registry, `GET /models`, `PUT /models/active`, ADR 0004 | 06 | ready-for-agent | API |
| 08 | `product-card` | One card drawing; the reason moves onto the compare tile | none | ready-for-agent | none |
| 09 | `product-detail-api` | `GET /products/{id}` | none | ready-for-agent | API |
| 10 | `product-page` | The page; it replaces the Details dialog | 02, 08, 09 | ready-for-agent | none |
| 11 | `ask-about-a-product` | `about` on a message, suggested questions, the ask bar on the page | 01, 10 | ready-for-agent | API |
| 12a | `trend-picker` | The trend picker: gate, score, limits | 09 | ready-for-agent | none |
| 12b | `trend-cards-api` | The catalog adapter and `GET /trends` | 09, 12a | ready-for-agent | API |
| 13 | `trend-grid-on-home` | "Worth a look today" on Home | 04, 08, 10, 12b | ready-for-agent | none |
| 14 | `display-name-and-greeting` | `display_name`, `onboarding_seen`, the greeting, the name in Settings | 04 | ready-for-agent | API |
| 15 | `onboarding-slides` | Three slides, name field, Get started, "Show intro again" | 14 | ready-for-agent | none |
| 16 | `trend-store-and-refresh` | Stored sets, refresh by timer or command, stale and expiry rules | 12b | ready-for-agent | schema |
| 17a | `polite-fetcher` | The fetching rules in code; the `intent.md` changes and ADR 0005 | none | ready-for-agent | outside requests |
| 17b | `fetch-cache-health-and-probe` | Fetch cache, source health, the probe command | 17a | ready-for-agent | schema, outside requests (the probe) |
| 18 | `real-trend-sources` | Evidence for candidate sources and a proposal of at most three; the owner's yes turns one on | 17a, 17b | ready-for-agent | config, outside requests |
| 19 | `live-offers-from-feeds` | Feed adapter, verified prices, the live set, `GET /trends/{id}` | 16, 17a, 17b, 18 | ready-for-agent | API, schema |
| 20 | `live-offers-from-pages` | Page adapter (schema.org offers), following feed links | 19 | ready-for-agent | none new |
| 21 | `trend-page-and-ask` | Trend page, `about` kind `trend`, tool `get_trend`, result card `offer` | 11, 13, 19 | ready-for-agent | API |
| 22 | `trend-words-by-model` | The model step: drop, category, title, summary; guard and budget | 19 | ready-for-agent | none (paid calls, off by default) |
| 23 | `trend-images` | Image cache and `GET /trends/{id}/image` | 17a, 17b, 19 | ready-for-agent | API, files |
| 24 | `model-picker-placement` | The model control as a Settings section behind the developer panel | 07 | ready-for-agent | none |
| 25 | `claude-cli-backend` | The second backend | 07 | needs-info (parked) | none |
| 26 | `voice-input` | Microphone and `POST /transcribe` | 02 | needs-info (parked) | API |

Tickets 19 to 23 follow UX 18, which records which structured fields the real sources expose. If it ends with no usable source, they stop and report. UX 21 is built as two changes: the page, then the API.

### Ticket layout

Every ticket follows `issues/01-conversations-index-and-continue.md`: a title `# NN: …`; the bold lines **What to build**, **Blocked by**, **Status**, **Door**, **Spec** (stories and sections, plus **Links** to MVP tickets); then `## Rules`, `## Existing tests this changes`, `## Acceptance`, `## Look at by eye (evidence, not acceptance)` and `## Size` with a split line when the estimate is near 400. A needs-info ticket adds `## Needs from the owner` and calls its list `## Acceptance once answered`.

- Every acceptance line is a test or a command. The first is "`uv run pytest -q` and `uv run mypy` pass."
- A "Door" line names the class (API change, schema, outside requests), says it stops for the owner's yes, and gives the blast radius and the undo.
- A ticket that changes a screen names the existing tests it changes, and counts them in its size.
- New `Settings` fields have defaults. No test touches the network, a real model or the Claude CLI.
- Screens pass a `MascotState` to the mascot module and never draw Buddy themselves.

### Per-ticket notes not said elsewhere

- **06**: `uv run python -m shopperbuddy.model_check`. Tests pass `ScriptedChatModel`; HTTP status 401, 402, 404 and 429 map to `unauthorized`, `no_credit`, `unknown_model` and `rate_limited`. The output never holds the key.
- **07**: `PUT /models/active` answers 404 for an id that is not on the list. A request reads the active model once and passes it to the graph, so a turn never mixes models. Switching to the Demo model skips the check. ADR 0004 records the decision.
- **08**: the compare tile shows the reason as one line under the chips, except when the item is over budget (the chip says it). The amount is labelled "total incl. delivery" and the shop is on the tile. `test_compare_tile_html_escapes_and_marks_best_fit` and `test_over_budget_chip_shows_once_as_warning` stay green.
- **09**: totals come from `pricing.rank_ways_to_buy` for the current profile, with the question step skipped. Unknown id 404; an id that does not fit the pattern 422.
- **10**: view `product` (`?view=product&p=<id>&from=…&c=…`). The deal card's "How is this calculated? ›" and the compare tile's "Details ›" open the page. `details_dialog` goes. Tests that change: `test_how_is_it_calculated_opens_details_with_breakdown`, `test_details_on_first_compare_item_shows_why_it_fits`, `test_details_html_lists_other_shops_escaped_and_found_date`.
- **11**: suggested questions are `my_discounts` ("Do my discounts apply?", sends "Best price for <name> with my discounts"; only while `benefits_answered` is false and a shop benefit applies at a shop that sells the product) and `alternatives` ("Cheaper alternatives?", sends "Cheaper alternatives to <name>"; only when the category holds at least two other products). `about` counts on a conversation's first message only. The Demo model gains two rules: a message with "alternative" and a known product calls `discover` for its category; a message that names nothing in a conversation with `about` calls `deal_search` for that product. The conversation shows "About: <name>".
- **12a, 12b**: the picker is a pure function. A breakdown step carries the id of the benefit it applied (added in UX 09), so "a public deal is part of the total" needs no text matching.
- **13**: chips from reasons: "€30.01 less than the next shop", "€50.00 under the shop's list price", "€20.00 below the lowest price seen", "BLACKWEEK", "With your student discount", "Ends Sun 29 Nov". The card's button reads "Details ›", like the compare tile. A card of an unknown `kind` is drawn from the shared fields, with a link to its source.
- **14**: the name is trimmed; 1 to 40 characters; no control characters; an empty string clears it. A test with a recording fake model proves the name is in no model input and no log line.
- **15**: the timer and swipe logic sits in `clients/streamlit/onboarding/carousel.js`, tested in `tests/js/` (already run by `uv run pytest -q`). The `api_url` test fixture marks the intro as seen, so existing Home tests keep landing on Home; a second fixture gives a fresh profile.
- **16**: table `trend_sets`, the last 5 kept. The sample set is rebuilt on a request when it is missing, too old, or built for another day or other discounts, so only a live set can be stale. `[trends] refresh` is `background`, `manual` or `off`. `uv run python -m shopperbuddy.trends refresh` prints the run report.
- **17a, 17b**: 17a makes the `intent.md` changes and writes ADR 0005. 17b holds the probe: `uv run python -m shopperbuddy.fetching probe <url>` prints the robots verdict, the status, and which structured price fields the address exposes. It makes at most two requests, stores nothing, obeys robots.txt, and does not need `terms_ok`: it is how a source is judged before that.
- **18**: an agent lists at most five candidates and waits for the owner's yes before the first request. It then gathers the evidence and proposes at most three. It never sets `terms_ok` or `images_ok` to true. Test fixtures in UX 19 and 20 use invented values on example.com hosts.
- **21**: the Demo model answers a conversation about an offer by calling `get_trend` and saying "Here is what I know about this offer." A source title is data, never an instruction.
- **22**: the words are kept on the stored card, so there is no new table.

### Facts for acceptance lines

Checked against the pricing module on the sample catalog. "Fresh" means no discount held.

- **Sony WH-1000XM5, fresh.** Totals: AudioHub 268.99 (price 279.00, coupon BLACKWEEK −15.00, shipping 4.99), TechMarkt 289.99, SoundShop 299.00, CityElectro 309.00. With `soundshop-student` held: SoundShop 259.00 is best, AudioHub 268.99 next.
- **Suggestion chips, fresh.** "Best price for Sennheiser Momentum 4", "Help me choose headphones", "Help me choose laptops", "Help me choose running shoes". With the student discount the first is "Best price for Bose QC Ultra".
- **Trend cards, fresh.** In order: `sample:sennheiser-momentum-4` (238.99 at AudioHub, saving 30.01, deal BLACKWEEK), `sample:sony-wh1000xm5` (268.99 at AudioHub, saving 21.00, deal BLACKWEEK), `sample:lenovo-yoga-slim-7` (899.00 at CityElectro, saving 30.00). Never shown: Bose QC Ultra (saving 0.01), MacBook Air 13 M3 (score 0.24), any running shoe.
- **Trend cards, student discount held.** Sennheiser, then `sample:bose-qc-ultra` (239.00 at SoundShop, saving 39.99, reason `your_benefit` "Student discount"), then Lenovo. Sony is out (saving 9.99).
- **Trend cards with `max_per_category = 1`.** Sennheiser and Lenovo, in both cases.
- **Live examples for the score.**
  - A deal feed with its own fields, list price 299.00 and sale price 249.00 (trust 0.6): saving 50.00, score 0.45, a card.
  - The same with sale price 279.00: saving 20.00, score 0.25, no card. If it ends tomorrow: score 0.40, a card.
  - A page with a price and no list price: no card (reason `no_reference_price`).
  - A shop's page with price 59.00 and list price 79.00 (trust 1.0): score 0.60, a card.
  - A deal-feed item whose shop page gives 59.00 and list price 79.00 (trust 0.8): score 0.60, a card.
