# UX hints (draft, not final)

Owner's raw thoughts from 2026-11-21, kept as hints to take influence from, not as decisions. Visual style chosen: **Option A, Calm Mint** (prototype removed, in git history as `docs/design/style-options.html`).

## What the owner said (paraphrased)

- Think about the flow and how many pages there are.
- Different scenarios need different designs:
  - **Know the product, want the price** (the owner's own last use case): show only the finished price. Minimal. Details only if asked.
  - **Comparing products** (Discovery): a grid. Each item looks visually different, has a few minimal chips ("high quality", whatever matters to this shopper) and one total price. Tap to open details.
- Home page = the chat. At first an AI design (orb) sits in the centre, with settings the shopper might want. Once the chat starts and content grows, it shrinks out of the way.
- Use designer best practice: ask why the shopper wants to see this. Keep the development mindset separate.

## Design reading (why the shopper wants each thing)

| Moment | Shopper's question | What to show | What to hide |
|---|---|---|---|
| Home, empty | "What can this do for me?" | Orb, one line, input, 2 starter chips (price / choose), settings | Everything else |
| Chat running | "Is it working on my thing?" | Messages; orb becomes a small header avatar | The big orb |
| Deal search answer | "What will I actually pay, and where?" | One number (total cost), shop, arrival, one button | Breakdown (behind "How?") |
| Compare grid | "Which one fits me?" | 2 to 4 cards: picture, name, 2 to 3 chips from *my* priorities, total cost, one "best fit" mark | Specs, breakdowns |
| Details | "Can I trust this before I buy?" | Total cost with breakdown, why it fits, other shops, freshness of the price | Nothing; this is the deep view |
| Settings sheet | "How much should it ask me? What does it remember?" | Assumption level, remembered facts with Forget, country/currency | |

## Page count

One screen (Home/Chat) plus two layers on top: **Details** (pushed page) and **Settings** (bottom sheet). Results live inside the chat as message cards, so the shopper never loses the conversation.

## Open (decide later)

- Grid columns on desktop (3 or 4) and max items before "show more".
- Which chips: from remembered priorities, or from the question asked.
- Whether Deal search shows the runner-up shop under the main answer.
