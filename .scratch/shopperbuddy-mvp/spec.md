Status: ready-for-agent

# Spec: ShopperBuddy MVP

Source of intent: `intent.md` (sections 2 and 9). Vocabulary: `GLOSSARY.md`. Decisions: `docs/adr/`.

## Problem Statement

A shopper who wants to buy something faces too many products and too many shops. They don't know which products are actually good for what they care about, and they can't see the real cheapest way to buy a chosen product. Coupons, deals, cashback programs and points they already hold are scattered across sites, and nobody combines them. Comparing all this by hand takes hours, and the result is still uncertain.

## Solution

ShopperBuddy is a shopping assistant the shopper talks to. It does two jobs.

- **Discovery**: the shopper names a need or product type. The assistant narrows what is good, judging products by default metrics (such as quality and budget fit) and dynamic metrics it defines for that category and the shopper's preferences.
- **Deal search**: the shopper picks a product. The assistant finds where it is available, collects prices, deals and shop benefits, keeps only the account benefits the shopper actually holds, combines them under their stacking rules, and recommends the lowest total cost.

Answers are minimal: the best option and only what matters, with a date on every price. A "How?" control shows the steps and the calculation on demand. The assistant remembers the shopper across conversations at three memory scopes (profile, category, product). It saves what it is sure of and asks one quick question only when it is torn between readings. The shopper sets an assumption level that controls how readily it assumes instead of asking. It never invents products or prices.

## User Stories

### Starting out

1. As a shopper, I want to start chatting without creating an account or logging in, so that I can get help immediately.
2. As a shopper, I want the assistant to work out my country and currency without asking me, so that I don't answer obvious questions.
3. As a shopper, I want to tell the assistant once about the cashback programs, coupons and points I hold, so that every Deal search can use them.
4. As a shopper, I want to tell the assistant once about brands or shops I avoid, so that it never recommends them.
5. As a shopper, I want to say which default metrics don't matter to me, so that recommendations stop weighing them.
6. As a shopper, I want to describe my budget habits once, so that the assistant fits suggestions to my spending style.

### Discovery

7. As a shopper, I want to name a need in plain words ("a quiet vacuum for a small flat"), so that I don't have to know product names.
8. As a shopper, I want the assistant to narrow the catalog to a short list of good products, so that I'm not overwhelmed.
9. As a shopper, I want products judged on quality and budget fit by default, so that the basics are always covered.
10. As a shopper, I want the assistant to propose metrics specific to the category (for example noise level for vacuums), so that the comparison reflects what matters for that kind of product.
11. As a shopper, I want dynamic metrics to reflect what I've said I care about, so that the short list fits me, not an average shopper.
12. As a shopper, I want to see why each short-listed product made the list, in a line or two, so that I can trust the choice.
13. As a shopper, I want to tell the assistant to drop or add a metric mid-conversation, so that I can steer the comparison.
14. As a shopper, I want the assistant to say plainly when nothing in the catalog matches, so that I'm not given a poor fit dressed up as a good one.
15. As a shopper, I want to move straight from a short-listed product into Deal search, so that I can go from "what" to "where" without repeating myself.
16. As a shopper, I want the assistant to remember my short list and my choice, so that I can come back to it later.
17. As a shopper, I want the assistant to remember the dynamic metrics and weights it learned for a category, so that my next search in that category starts smarter.

### Deal search

18. As a shopper, I want to name a specific product and get where it is available, so that I know my buying options.
19. As a shopper, I want prices from each shop that sells it, including shipping, so that I compare real costs.
20. As a shopper, I want the assistant to look for current deals and coupons for that product, so that I don't miss a discount.
21. As a shopper, I want the assistant to check each shop for cashback, points and other benefits, so that hidden savings are counted.
22. As a shopper, I want only benefits I actually hold to count, so that I'm not promised savings I can't get.
23. As a shopper, I want benefits combined only where their stacking rules allow, so that the saving is achievable.
24. As a shopper, I want to be told when a stacking rule is unknown, and shown the safe best case, so that I'm not misled.
25. As a shopper, I want one recommended way to buy with its total cost, so that I can act quickly.
26. As a shopper, I want a date on every price, so that I know how fresh it is.
27. As a shopper, I want the assistant to warn me when a price or deal is stale, so that I check before buying.
28. As a shopper, I want a recently found best deal reused when it's still fresh, so that repeat questions are fast.
29. As a shopper, I want to see a runner-up option when it's close in total cost, so that I have a fallback.

### "How?" explanations

30. As a shopper, I want answers kept minimal by default, so that I see only what matters.
31. As a shopper, I want a "How?" control on each recommendation, so that I can see the steps and the calculation only when I want them.
32. As a shopper, I want the "How?" view to list each price, deal and benefit applied, with dates, so that I can verify the result myself.

### Memory and assumptions

33. As a shopper, I want the assistant to remember me across conversations, so that I don't repeat myself.
34. As a shopper, I want things it learns filed at the right memory scope (profile, category or product), so that a preference for one product doesn't leak into everything.
35. As a shopper, I want the assistant to save what it's sure of without asking, so that I'm not interrupted.
36. As a shopper, I want one quick question, with ready choices, when it's torn between readings (for example "blue in general, or just for this product?"), so that answering takes one tap.
37. As a shopper, I want to set an assumption level, so that I control how often it asks versus assumes.
38. As a shopper, I want a higher assumption level to mean fewer questions, so that the control behaves as expected.
39. As a shopper, I want to correct something it remembered, so that wrong assumptions don't stick.
40. As a shopper, I want a correction to move a memory to the right memory scope when that's the real issue, so that the fix is precise.
41. As a shopper, I want to see what the assistant remembers about me, so that I know what it's using.
42. As a shopper, I want to delete something it remembers, so that I stay in control of my data.

### Trust and safety

43. As a shopper, I want the assistant never to invent a product or price, so that I can trust every answer.
44. As a shopper, I want a polite, clear message when a lookup fails, so that I'm not given a guess.
45. As a shopper, I want my personal details kept out of logs and traces, so that my privacy is protected.
46. As a shopper, I want product descriptions unable to steer the assistant, so that a shop can't manipulate recommendations.
47. As a shopper, I want overly long or malformed input handled gracefully, so that the app doesn't break.
48. As a shopper, I want the assistant to stop after a sensible number of steps, so that it never loops forever.

### Developer and reviewer

49. As the developer, I want the model, prompts, enabled tools and iteration limit set in a config file, so that the shopper never sees developer settings.
50. As the developer, I want API keys only in an environment file that is never committed, so that secrets stay safe.
51. As the developer, I want each tool switchable on or off in the config file, so that I can show and test the plugin-style design.
52. As the developer, I want every agent run traced in LangSmith, so that I can see each step and debug it.
53. As the developer, I want the agent behind an HTTP API with streaming replies, so that any front end can replace Streamlit later.
54. As the developer, I want a seeded sample catalog shipped with the app, so that it runs without outside services.
55. As the reviewer, I want a README with how to run it and example conversations for both jobs, so that I can try it quickly.
56. As the reviewer, I want the technical decisions documented, so that I can follow the reasoning.
57. As the reviewer, I want a "known limits and next improvements" section, so that I can judge the developer's reflection.

## Implementation Decisions

### Architecture

- Python. LangChain + LangGraph for the agent; Sprint 3 techniques first (custom state and reducers, conditional edges, checkpointer, long-term store, middleware, human-in-the-loop interrupts).
- API-first backend (ADR 0001): a FastAPI service wraps the agent and exposes chat with streaming replies. Streamlit is the first client and talks only to the API.
- Models through OpenRouter using the OpenAI-compatible client. The model name lives in the config file.

### Modules

- **Agent graph**: one LangGraph app. A router reads the shopper's request and routes to the Discovery branch or the Deal search branch. Both share state and memory.
- **Discovery branch**: a goal-based ReAct agent that searches the catalog, proposes dynamic metrics, ranks a short list, and stores what it learns.
- **Deal search branch**: fixed steps, in order: availability and prices, then deals, then shop benefits matched to benefits the shopper holds, then combine and rank by total cost, then answer with a date on every price. A fresh cached deal short-circuits the steps.
- **Pricing module** (deep module, ADR 0002): one function takes offers, deals, shop benefits, the shopper's held benefits and stacking rules, and returns ranked options with total cost and a step-by-step breakdown, including an "unconfirmed stacking" flag. No LLM arithmetic anywhere.
- **Catalog and offers store**: read-only access to products, shops, offers, price history, deals and benefit rules.
- **Memory module**: reads and writes facts at a memory scope (profile, category, product), each with a confidence. Writes below the threshold set by the assumption level become one quick question to the shopper (a LangGraph interrupt) instead of a write. Corrections can move a memory to a different scope.
- **Middleware**: input validation (length, format, injection phrases), PII redaction before logs and traces, catalog and offer text treated as untrusted data, scoped memory writes, iteration limit.
- **Config**: one config file for model, prompts, enabled tools, iteration limit, default metrics list and cache freshness; `.env` for keys; a committed `.env.example` with names only.
- **Streamlit client**: chat, minimal answers with a "How?" expander, an assumption level slider, a view of remembered facts with delete.

### Tools (11, each switchable in config)

`search_products`, `get_product`, `get_offers`, `get_price_history`, `get_deals`, `get_shop_benefits`, `compute_total_cost` (calls the pricing module), `get_cached_deal`, `save_deal`, `recall`, `remember` (`recall` and `remember` take scope and confidence). Product tools are read-only.

### Data

- Two SQLite files. Threads file: the checkpointer's per-conversation messages and working state (short-term memory). App file: catalog, shops, offers, price history, deals, benefit and stacking rules, default metrics, shopper profile, category and product memories, cached deals (long-term memory and app data).
- Initialization seeds the catalog, shops, offers, price history, deals, benefit and stacking rules, and the default metrics list from sample data.
- One shopper profile, no login. Country and currency inferred from the client's locale; one currency per catalog.

### API contract (shape, not final names)

- Send a shopper message on a conversation and receive a streamed reply.
- Each reply carries: the minimal answer, the "How?" steps (each price, deal and benefit applied, with dates), and any pending quick question with its choices.
- Answer a pending quick question.
- Read, correct and delete remembered facts.
- Read and set the assumption level.

## Testing Decisions

- Good tests check behaviour a client can see (replies, "How?" steps, quick questions, remembered facts, totals), never internal node or state details. Changing the graph's shape must not break them.
- **Seam 1, the HTTP API**: tests call the API as a client would. The LLM is replaced by a scripted fake chat model, and the app file is seeded with a small fixed sample catalog. Fast, free, repeatable; runs on every change.
- **Seam 2, the pricing module**: tested directly with many cases: single offer, shipping, one coupon, coupon plus cashback, two coupons (not allowed), points valuation, unknown stacking rule (safe best case plus flag), benefit the shopper doesn't hold (ignored), ties, stale offers.
- Edge cases through the API seam: no catalog match, stale price warning, tool failure (polite stop, no guess), invented product refused, iteration limit reached, injection text in a product description ignored, ambiguous inference produces one quick question, high assumption level saves without asking, correction re-scopes a memory, PII absent from logs.
- **When to switch to the real model**: keep the fake-model tests as the everyday suite. Add a small opt-in live suite against the real model through OpenRouter (not run by default, since it costs money and varies) once the first end-to-end Deal search works with the fake model. After that, run it before each milestone, after any prompt or model change, and before the review, with traces checked in LangSmith.
- Prior art: none in this repo yet. The Sprint 3 course exercises (SQLite checkpointer, remember tool, Streamlit client) are the reference pattern.

## Out of Scope

- Purchasing or checkout; the assistant only shows ready results.
- Live scraping of websites. Later, only public pages that need no login.
- Login, multiple shoppers, or shop account sign-ins.
- Multiple currencies.
- Mobile, Flutter, React Native, native iOS or Tauri front ends (possible later as API clients).
- Feedback-loop learning and evaluation reports (not chosen optional tasks).

## Further Notes

- Graded optional tasks covered: long-term memory and security guard (medium), LangSmith observability (hard).
- Still open, decide during implementation and record in `intent.md`: the exact default metrics list, the assumption level default, how a correction chooses the new memory scope, the cache freshness window, the default model name.
- Must be explainable in review: why an agent and not prompting or RAG, the difference between the router and the ReAct branches, how function calling works, and where security lives.
- Later live data (not in this spec): Crawl4AI for public pages, Bright Data Web MCP for anti-bot sites; any static source named later is read the simplest way that works (official API or feed, plain download, Crawl4AI, then Bright Data). See `intent.md` section 9.
