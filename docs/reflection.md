# Reflection: limits, improvements, and why an agent

This page says honestly what ShopperBuddy does not do yet, what I would build next, and why the core is an agent instead of a prompt or a RAG pipeline. Terms come from [`GLOSSARY.md`](../GLOSSARY.md); how to run the app is in the [README](../README.md).

## Known limits

### Data

- **Sample catalog only.** Deal search and Discovery work on an invented catalog: 3 categories, 10 products, 6 shops, with made-up offers, deals, shop benefits and metric scores. Every card says "Sample data". The answers are only as good as that data; no real shop is searched.
- **One live source, for trends only.** The single live **Trend source** is the mydealz RSS feed. It feeds Home's **Trend cards**, not Deal search. Pictures are off (`images_ok = false`, the terms grant none), and only the title, link, merchant price and date are read. Many feed items carry no reference price, so the gate drops them and the sample set stays in their place.
- **Dated prices, no live refresh.** Prices carry a date and a stale warning, but nothing re-reads a shop to update an **Offer**; a **Cached deal** is reused for 24 hours whatever happens at the shop.
- **One country and one currency.** Country and currency are inferred from the browser locale, and the sample catalog has one currency. A delivery deadline ("delivered by Friday") is not a filter: the card shows the arrival date, but no tool takes a deadline.

### The Demo model

- **Keyword rules, not language understanding.** Without a key the **Demo model** routes by substring matches: a product name or alias, a category keyword, words such as "drop", "add", "the best one" or "alternatives". Anything else gets one fixed reply. A metric that is already in the list ("also durability") or not in it ("drop performance") changes nothing.
- **No memory with the Demo model.** Its rules never call `remember`, `recall` or `move_memory`, so long-term memory, its **Quick question** and corrections show only with a real model.
- **Fixed sentences.** Its replies are a handful of fixed lines; the cards carry the content.

### The agent and the real model

- **One extra model call per turn.** The router asks the model for a goal before the tool agent runs. That keeps each goal's tools small but adds latency and cost on every message.
- **Model-dependent behaviour.** With a real model, whether it calls the tools in the intended order, picks good metrics or saves a fact at the right scope depends on the model and the prompt. The live-model tests cover three conversations, not a full evaluation set.
- **The `deal_search` shortcut tool is unused** in the routed graph (no goal lists it); it stays for the unrouted graph and as a config switch.

### Security and operations

- **No login and no API authentication.** The app is a single-shopper local demo. The servers bind to `127.0.0.1`; anyone who can reach the API can read and change the one profile and its memories.
- **The injection guard is a phrase list.** It catches common steering phrases, including Unicode tricks, but a reworded attack can pass. The real protection is structural (prices in code, read-only product tools, facts as data, tools per goal), and that is also the honest limit: a model can still be talked into a misleading sentence, just not a wrong number on a card.
- **Redaction covers traces and logs only.** Emails, phone numbers and key-like tokens are replaced before a LangSmith trace or a log line is written. What the shopper types still goes to the model provider as written, and stored chats are not redacted.
- **SSRF check without DNS.** The fetcher refuses private, loopback, link-local and reserved IP literals and off-list redirect hosts, but a hostname that resolves to a private address is not caught (marked as a shortcut in `fetching.py`). Sources come only from the developer's config file, which limits the risk.
- **Small blocking SQLite calls** run inside async API handlers (marked as a shortcut in `api.py`); fine for one shopper, not for many.
- **A model switch is forgotten on restart** (by design, see ADR 0004).

## Next improvements

In the order I would do them:

1. **Real shop data for Deal search.** Read offers the same polite way trends are read (feed or schema.org `Offer` first, then a plain download, then Crawl4AI, Bright Data only if blocked), with the date and source on every price. The pricing module already takes offers as data.
2. **An evaluation set.** Turn the example conversations and the edge cases into a scored set (right tools called, right product, no invented price, right memory scope) and run it on every prompt or model change; choose the model by those results and cost.
3. **A delivery deadline.** Add a deadline argument to Deal search and drop shops that cannot deliver in time.
4. **Login and per-shopper data.** Accounts, one profile and memory store per shopper, and authentication on the API before it runs anywhere but a laptop.
5. **Stronger guard.** Add a small classifier model for injection next to the phrase list, PII redaction before text goes to the model provider, and a DNS check that refuses a host resolving to a private address.
6. **Memory you can see.** A Settings list of remembered facts with move and forget buttons (the API endpoints exist), and price watches on a product.
7. **More trend sources.** More feeds whose terms allow it, and pictures where a source grants them.

## Why an agent, and when prompting or RAG fits better

### Why an agent here

A Deal search is not one lookup. The next step depends on what the last one found:

- a fresh **Cached deal** ends the search after two tool calls;
- a missing answer about the shopper's discounts turns into a **Quick question** before any total;
- no matching product stops the search with a plain "not found", followed by general advice (what to look for, where to look) with every price sentence stripped in code;
- a failed tool stops politely instead of guessing;
- an unsure fact about the shopper is saved or asked about, depending on the **Assumption level**.

That is the definition of an agent from the course: an LLM with state and tools in a loop that observes, decides and acts until a stopping rule. If I fixed the steps in code, it would be a pipeline, and every branch above would be a hand-written special case. The router plus a goal-based ReAct agent keeps the branching in the model's choices while code keeps the guarantees: the iteration limit, tools per goal, and totals computed by `compute_total_cost`.

The agent does not do the parts where a mistake costs money. Price arithmetic and stacking rules are plain tested code (ADR 0002), and the model only chooses which tool to call next and writes one sentence.

### Which kind of agent

| Agent type | How it decides | Fits ShopperBuddy? |
|---|---|---|
| Simple reflex | A fixed rule per input, no memory. | No: the Demo model's keyword router is close to this, and it is the reason it understands so little. |
| Model-based reflex | Rules plus an internal picture of the world. | No: rules still fix each step; a Deal search branches on what tools return. |
| Goal-based (ReAct) | Picks the next action that moves towards a goal, from what it observed. | Yes: each goal (`deal`, `discover`) has its own tools, and the model loops until the goal is met or a stopping rule ends it. |
| Utility-based | Scores the possible outcomes and picks the best one. | In part, but in code: the trend score and the Compare grid's best fit are utility scores, computed by plain functions, not by the agent. |
| Learning | Changes its behaviour from feedback over time. | Not yet: long-term memory stores facts, but the agent's policy does not learn from them. |
| Multi-agent | Several agents with their own roles work together. | Not needed yet: one tool agent per goal behind a router is enough. |

ShopperBuddy is goal-based with a router in front: the router picks one goal per message, and the goal-based ReAct agent for that goal sees only its own tools. The router is a classifier, not a second agent.

A utility-based agent would fit when the shopper wants trade-offs weighed in one answer (price against delivery time, shop trust and returns), with a scoring function the agent calls and explains. Multi-agent would fit when the work splits into parts that run on their own: for example one agent that reads shop offers, one that checks coupons and one that writes the answer, each with its own tools and limits. Both add cost and are harder to test, so they come after real shop data and an evaluation set.

### When each approach fits

| Approach | Fits when | In this project |
|---|---|---|
| Prompt engineering | The answer needs only the model's general knowledge and the text in front of it, with no fresh facts and no actions. Cheapest and fastest. | The system prompt, the clarify question and the one-sentence replies. Not enough alone: the model would invent products and prices. |
| RAG | The answer is in a body of documents and one retrieval step is enough: search, put the passages in the prompt, answer. | Would fit a "what is the return policy of shop X" helper over shop terms. It does not fit Deal search: the answer is a computed total, not a passage, and the steps vary per request. |
| Agent | The task needs several steps whose order depends on what each step finds, actions with side effects (saving a deal or a memory), or a decision to ask or stop. | Deal search and Discovery. Retrieval is one of the agent's tools here (`search_products`, `get_offers`), so it is close to agentic RAG over structured data. |

Rule of thumb: start with a prompt; add retrieval when the model lacks the facts; move to an agent only when the steps cannot be fixed in advance, and then keep the parts that must be right (math, permissions, limits) in code.
