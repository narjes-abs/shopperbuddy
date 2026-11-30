# Intent: ShopperBuddy

This file says what is being built, why, and what "done" means. Read it before changing anything in this repo. It does not describe how the code works; the code and README do that.

## 1. Goal

Design and build an app with an AI agent on the backend that solves a real problem for real users. The domain, tools and architecture are my choice.

- Stack: Python, LangGraph / LangChain, an OpenAI-compatible model API, Streamlit for the first UI.

## 2. Agent purpose

Decided in a grilling session.

- Agent: ShopperBuddy, an AI shopping assistant (terms in `GLOSSARY.md`).
- Problem it solves: shoppers face too many products and hidden savings (cashback, coupons, points), so the real best choice and the real cheapest total cost are hard to see.
- Target users: everyday online shoppers who want a decision without doing the comparison work.
- Two jobs: **Discovery** (shopper names a need; the agent narrows what is good using default and dynamic metrics) and **Deal search** (shopper picks a product; the agent finds where to buy it for the lowest total cost, using the benefits the shopper holds).
- Why an agent and not plain prompting or RAG: the next step depends on what it finds (stale price, missing coupon, ambiguous preference), and it must decide when to ask or stop.

## 3. What done means

1. Agent purpose: clear purpose, why it is useful, target users.
2. Core functionality: the main features work, the primary tasks are done well, user interaction is included.
3. User interface: user-friendly and intuitive, covers all functionality.
4. Technical implementation: suitable tools and libraries, proper error handling, handles real-world usage.
5. Documentation: how to use the agent, examples of common use cases, explanation of technical decisions.

## 4. Constraints and rules

- Code and docs must be generic: no secrets, API keys, personal data or machine-specific paths committed. Keys go in environment variables; ship an `.env.example`.
- Set a maximum iteration limit on the agent loop to prevent runaway loops.
- Put security logic in code or middleware, not only in prompts (prompts are fragile).
- Extras come only after the core works.

## 5. Questions the design must answer

The design must make these easy to explain:
- the problem, the users, and why an agent fits;
- how the agent loop works in my code, and how it differs from a pipeline;
- how function calling is implemented;
- where state, memory and middleware live;
- error scenarios and edge cases, and how they are handled;
- security considerations and what I would improve next;
- when I would use prompt engineering, RAG or an agent instead.

## 6. Decisions made

Decided in the `/grill-with-docs` session.

### Required decisions

| # | Decide | Decision |
|---|---|---|
| 1 | Purpose | Shopper assistant that helps decide what to buy and where to buy it cheapest (section 2) |
| 2 | Target users | Everyday online shoppers |
| 3 | Core features | Discovery with default and dynamic metrics; Deal search over offers, deals and shop benefits; minimal results with a "How?" button that shows the steps and calculation; a shopper-set **assumption level** slider for how readily the agent trusts what it inferred (a later correction can move a memory to a different scope) |
| 4 | UI framework | Streamlit as the first client of an HTTP API; Flutter, React Native, native iOS or Tauri can replace it later (see `docs/adr/0001-api-first-agent-backend.md`). Tauri stays a possible later client. |
| 5 | Language and libraries | Python, LangChain + LangGraph, FastAPI backend; models through OpenRouter with the OpenAI-compatible client |
| 6 | Tools (function calls) | 15 small single-purpose tools, each switchable in `[tools]` in the config file: `search_products`, `get_product`, `get_offers`, `get_price_history`, `get_deals`, `get_shop_benefits`, `get_trend`, `deal_search`, `compute_total_cost` (plain code), `get_cached_deal`, `save_deal`, `recall`, `remember`, `move_memory`, `update_setting` (`recall` and `remember` take scope and confidence). |
| 7 | Agent type | A router sends each request to a goal-based ReAct agent (Discovery or Deal search); memory lets the agent improve over time |
| 8 | Error handling and edge cases | Never invent a product or price; show the date on every price; say plainly when nothing matches or data is stale; stop politely when a tool fails; test no match, stale price, tool failure, clashing coupons |
| 9 | Security | Middleware for input validation, PII redaction, untrusted catalog text, read-only product tools, scoped memory writes, iteration limit; no login anywhere; API keys only in `.env` |
| 10 | Knowledge base | Local sample catalog: products, shops, offers, price history, deals, benefit rules with stacking rules as data (see `docs/adr/0002-price-math-in-code-with-stacking-rules-as-data.md`) |
| 11 | Why an agent, not just prompting or RAG | See section 2 |
| 12 | Documentation | README with how to run and example conversations for both modes; `GLOSSARY.md` and `docs/adr/` as the technical decisions; a "known limits and next improvements" section |

### Extras

| Goal | Decision |
|---|---|
| Extras | Long-term memory; security guard with developer settings (model, prompts, tool toggles, iteration limit) in a config file plus `.env`, with a developer panel that is off by default |
| Extra | LangSmith observability |

### Memory and data design

- Short-term memory: chat messages and working state, per conversation thread, saved by the checkpointer in a threads SQLite file.
- Long-term memory and app data: catalog, offers, price history, deals, benefit rules, shopper profile, category and product memories, and cached deals, in a second SQLite file.
- Memory scopes: profile, category, product.
- The agent saves what it is sure of at the right scope and asks one quick question only when torn between readings; unsure inferences are held in the conversation until answered. The assumption level slider changes how sure is sure enough.
- Initialization data (ships with the app): catalog, shops, offers, price history, benefit and stacking rules, default metrics list.
- Given once by the shopper: country and currency (inferred, not asked), budget habits, brands to avoid, benefits held, default metrics that do not matter to them.
- Learned per category or product: dynamic metrics and weights, shortlist and choice, feedback and decisions, cached best deals, price watches.

### Deal search flow

Availability and prices, then deals, then shop benefits matched to what the shopper actually holds, then combine and rank by total cost, then answer with a date on every price.

### Out of scope for now

Purchasing or checkout, multiple shoppers or login, multiple currencies (one currency, country inferred from locale or IP), the mobile or Tauri front end. (Live reading of trend sources is in scope since 2026-11-22: public pages only, no logins, each site's terms and robots.txt.)

### Later: live data sources

- Feeds and pages with structured data are in scope for trend sources (decided 2026-11-22). Crawl4AI and Bright Data stay later.
- Scraping public pages: Crawl4AI (open source, runs locally, has MCP support).
- Sites with anti-bot protection: Bright Data Web MCP (free monthly allowance, reportedly about 5,000 requests, no card; check the current limit before relying on it).
- Static sources the shopper or developer names later: read each one the simplest way that works (official API or feed first, then a plain download, then Crawl4AI, then Bright Data only if blocked).
- Public pages only, no logins; respect each site's terms and robots.txt.

### Settled in the spec and code

- Default metrics list: `[discovery.default_metrics]` in `config/shopperbuddy.toml`.
- Country and currency: inferred from the browser locale, no outside service (IP lookup stays later).
- Default model name: `[model] name` in `config/shopperbuddy.toml`.
- Slider default and how a correction re-scopes a memory: `.scratch/shopperbuddy-mvp/spec.md` and `GLOSSARY.md`.
- `graphify-out/` is local only (in `.gitignore`); rebuild it with `/graphify` in a fresh clone.
