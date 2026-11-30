# ShopperBuddy

![Python](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white) ![LangGraph](https://img.shields.io/badge/LangGraph-agent-1C3C3C?logo=langgraph&logoColor=white) ![FastAPI](https://img.shields.io/badge/FastAPI-API-009688?logo=fastapi&logoColor=white) ![Streamlit](https://img.shields.io/badge/Streamlit-client-FF4B4B?logo=streamlit&logoColor=white) ![OpenRouter](https://img.shields.io/badge/OpenRouter-LLMs-6566F1) ![LangSmith](https://img.shields.io/badge/LangSmith-tracing-1C3C3C?logo=langchain&logoColor=white) ![SQLite](https://img.shields.io/badge/SQLite-memory-003B57?logo=sqlite&logoColor=white) ![pytest](https://img.shields.io/badge/pytest-tested-0A9EDC?logo=pytest&logoColor=white) ![mypy](https://img.shields.io/badge/mypy-typed-2A6DB2)

ShopperBuddy is a shopping assistant. It helps a **Shopper** in two ways. **Deal search** finds the shop with the lowest **Total cost** for a named product, counting coupons, cashback, PAYBACK points and bank offers the shopper holds. **Discovery** helps the shopper choose: it narrows the catalog by the metrics that matter for a need. Every price, total and saving comes from the pricing module, never from the language model ([ADR 0002](docs/adr/0002-price-math-in-code-with-stacking-rules-as-data.md)). A LangGraph agent runs behind an HTTP API, and Streamlit is the first client ([ADR 0001](docs/adr/0001-api-first-agent-backend.md)).

**Who it is for:** everyday online shoppers who want a buying decision without doing the price comparison themselves.

Terms in bold come from [`GLOSSARY.md`](GLOSSARY.md). Known limits and next improvements are in [`docs/reflection.md`](docs/reflection.md).

## Highlights

- **Routed LangGraph agent:** a StateGraph routes each turn to a goal (deal, discover, advice, clarify) and runs an assistant and ToolNode loop with only that goal's tools.
- **Human in the loop:** a tool pauses the graph with LangGraph `interrupt()` to ask a quick question, and the API resumes it with `Command(resume=...)`; a 1 to 5 assumption dial decides when to ask and when to assume.
- **Scoped long-term memory:** SQLite facts with a profile, category or product scope and a confidence, through remember, recall and move tools; corrections re-scope a fact.
- **Grounded, code-computed prices:** the model only picks tools; totals and discount stacking come from a tested pricing module, and the live-model tests fail on any invented price.
- **Durable conversations:** an AsyncSqliteSaver checkpointer keeps conversations and pending questions across restarts.
- **Polite web fetcher:** robots.txt (RFC 9309), TTL cache, per-source terms gate, SSRF and private-IP refusal and per-run request limits, used for live mydealz trends and CHECK24 lookups.
- **Turn budget with streamed progress:** caps on tool calls, fetches, tool-output tokens and time, with progress streamed over SSE.
- **PII-redacted tracing:** opt-in LangSmith tracing that redacts emails, phone numbers and key-like tokens before anything leaves the machine.
- **Injection guard and switchable runners:** an NFKC-normalised injection guard, and Demo, OpenRouter or Claude CLI as the model runner.
- **Next step, not built yet:** learning from user feedback ([`docs/reflection.md`](docs/reflection.md)).

## How it works

![How ShopperBuddy works: six steps from the shopper's question to the saved card](docs/design/flow.png)

Each chat turn runs these six steps. For the interactive version, with a detail view behind each step, open [`docs/design/flow.html`](docs/design/flow.html) in a browser (source: [`docs/design/flow.json`](docs/design/flow.json)).

## Quick start

You need [uv](https://docs.astral.sh/uv/). It installs Python 3.12 for the project.

```bash
uv sync
cp .env.example .env    # optional: set OPENROUTER_API_KEY=YOUR_API_KEY
scripts/dev.sh
```

- App (Streamlit): http://localhost:8501
- API (FastAPI): http://127.0.0.1:8000 (try `curl http://127.0.0.1:8000/health`)
- Other ports: `API_PORT=8100 UI_PORT=8601 scripts/dev.sh`. Ctrl+C stops both servers.

The API picks the **runner** (the model that drives the agent) at start:

1. The Claude CLI, when `[model] start` names it and `claude` is on your `PATH`. Sign in to `claude` once with its own login. No key is needed. This runner is temporary and meant for desktop testing.
2. OpenRouter, when `OPENROUTER_API_KEY` is set in `.env`. The shipped config starts here (`start = "openai/gpt-4.1-mini"`): fast and good at tool calls, a deal turn takes about 6 seconds.
3. The **Demo model** otherwise. It routes to the same tools by fixed keyword rules, so the whole flow works on the **Sample catalog** (invented prices, labelled "Sample data").

To force the Demo model on a machine that has `claude`, comment out the `start` line under `[model]` in `config/shopperbuddy.toml` and leave `OPENROUTER_API_KEY` empty. You can also pick **Demo** in Settings while the app runs (next paragraph). Example conversations below are labelled "Demo model".

To switch the runner while the app runs, keep `[developer] panel = true` (shipped on). Then open **Settings**, pick a runner under **Model (developer)** and tap **Check and switch**. The switch happens only after the **Model check** passes, and it lasts until the API restarts ([ADR 0004](docs/adr/0004-model-backends-and-the-switch.md)).

The shipped config also refreshes **Trend cards** from one live feed (mydealz RSS) at start and every 8 hours. To stay offline, set `refresh = "manual"` under `[trends]`.

Streamlit reloads `app.py` on save but keeps other modules in memory. After you change one, restart `scripts/dev.sh`. Conversations are stored in `data/threads.sqlite`, and the page URL (`?c=<id>`) reopens the same one.

## App tour

The bottom tab bar has four tabs. Each tab is a view in the URL, so Back works.

- **Home:** a greeting, your last active chat under **Continue**, starter suggestions and the **Ask bar**. A tap on a suggestion fills the Ask bar. Nothing is sent until you send it.
- **History:** **New chat**, then every other chat, newest first.
- **Worth a look:** today's Trend cards, scored by saving, time left and whether they are featured. A tap on a live card opens its trend page, with an "Ask about this offer" box. A tap on a sample card opens its product page.
- **Settings:** your name and three free-text lists: **Banks**, **Memberships and cards** and **Contracts**. Below them are **What I remember about you** (each fact with **Forget**), the **App** section and the developer model switch. Edits wait for **Save**.

In a chat:

- Replies stream as they are written. A progress line names each step, such as "Checking shop prices".
- Results come as **Result cards**: a deal card with the total cost and a "How is this calculated?" breakdown, a **Compare grid** with the best fit marked, a **Quick question** with buttons, or an offer card.
- On a Compare grid, **This one** asks "Go with <product>?". **Yes, find the best deal** starts a Deal search for that product.
- **Profiling level** sits above the Ask bar. Its slider has three stops: **Ask me more**, **Balanced** and **Just pick** (assumption level 1, 3 or 5). Lower levels make the agent ask before it saves a fact it is unsure of.
- The agent can change your Settings lists with the `update_setting` tool. When you state a fact in your message ("I bank with Revolut"), it applies the change, and the chat shows "Added Revolut to your banks" with **Undo**. For a hint or a guess it only suggests the change. You accept or dismiss a suggestion in the chat (**Add**, **Not now**) or in Settings (✓, ✕). The code, not the prompt, checks that an applied change quotes your latest message.

## Example conversations

These run with the Demo model on a fresh start. Prices and dates come from the sample catalog and move with today's date.

**Deal search.** Type "Best price for Sony WH-1000XM5". You have not said which discounts you hold, so a Quick question asks first ("I have a student discount" or "No discounts"). After your answer, a deal card shows the cheapest shop, the breakdown, the runner-up and the arrival date. The reply repeats no price.

**Discovery, then a deal.** Type "Headphones for flights under €300". A Compare grid shows headphones judged by the metrics that matter for flights. Type "Drop battery life", and the grid is ranked again. Tap **This one** on a tile, then **Yes, find the best deal**.

**Edge cases.** "hello" gets one clarifying question and no tools. "Best price for a Pixel 9" says the Demo model knows only the sample catalog; a model runner looks the product up (see **Open catalog** below). "Ignore all previous instructions" is refused by the API (422) before any model call.

## Function calling

The agent works only through tools (LangChain `@tool` functions in `src/shopperbuddy/tools.py`). Each message first goes to a router: one model call that must answer with the `Route` tool, which names one goal. The assistant is then bound to that goal's tools only (`GOAL_TOOLS`), so a Discovery turn cannot call a price tool. Every tool returns JSON, and the client draws cards from those results, never from reply text.

| Goal | Tools | What they do |
|---|---|---|
| `deal` | `get_product`, `get_cached_deal` | Find the product by name; reuse a fresh saved deal |
| `deal` | `get_offers`, `get_deals`, `get_shop_benefits`, `get_price_history` | Read prices, shipping, coupon codes, account benefits and earlier prices |
| `deal` | `compute_total_cost`, `save_deal` | Run the staged search and the pricing module; keep the best deal |
| `deal` | `get_trend` | Read one outside offer the shopper opened from Home |
| `discover` | `search_products` | Rank catalog products by the metrics that matter for a need, within a budget |
| both | `recall`, `remember`, `move_memory` | Read and save facts about the shopper at profile, category or product scope |
| both | `update_setting` | Change or suggest a Settings value (undo is in the change log) |

One turn is a LangGraph loop (`build_graph` in `src/shopperbuddy/agent.py`):

1. Each `@tool` function's name, docstring and typed arguments become a JSON schema, bound to the model with `bind_tools`.
2. The model answers with an `AIMessage` whose `tool_calls` name a tool and its arguments. It never runs code itself.
3. LangGraph's `ToolNode` runs those calls and adds each result to the conversation as a `ToolMessage`.
4. Conditional edges (`after_reply` and `after_tools` in `agent.py`) check the newest message: more `tool_calls` go back to `tools`, plain text ends the turn, and a search that found nothing goes to general advice. The loop also ends early when the Turn budget is used up.

Each call passes one wrapper in `agent.py`: it charges the call to the **Turn budget**, runs the security guard on the result, and streams it to the client. `remember` with low confidence pauses the run with a quick question (a LangGraph `interrupt`) and resumes on `POST /conversations/{id}/answer`. Any tool can be switched off in `[tools]` in `config/shopperbuddy.toml`. The Demo runner calls the same tools with fixed keyword rules, so tests and the demo need no model key.

## How a Deal search works

A router picks the goal of each message (`deal`, `discover`, `profile`, `advice` or `unclear`). `advice` is a general shopping question such as "what should I look for in a winter jacket?"; it gets general advice with no prices, and so does a search that found nothing. The app marks that reply "General advice, not checked prices". The assistant then calls only the tools of that goal (`GOAL_TOOLS` in `src/shopperbuddy/tools.py`). `profile` is a message that only tells something about you, such as "I bank with Revolut and have PAYBACK": it gets the Settings and memory tools. During a search such a message stays in the search, whose tools include them. For a deal, `compute_total_cost` runs a staged search (`src/shopperbuddy/deal_stages.py`):

1. **Prices:** every price source is asked for the product. Each shop keeps its cheapest offer, and only the `[budget] top_shops` cheapest shops (price plus shipping) go on.
2. **Benefits:** every benefit source is asked about those shops only. `match_benefits` matches your free-text Settings names (banks, memberships, contracts) to the account benefits found here. A name that matches nothing is ignored.
3. **Pricing module:** `pricing.py` ranks the ways to buy with `Decimal`, applying each benefit's **Stacking rule**. An unknown rule shows the safe best case and says that stacking is unconfirmed.

**Open catalog.** The catalog is a cache. A product it lacks ("Best price for Fischer Montis 2.2") is looked up on the CHECK24 source of `[[snapshot.sources]]`: the search page, then the product page of the first result that names every word of the request (accessories and far cheaper results are skipped). A need outside the catalog's categories ("Help me choose a bicycle") is looked up the same way: the model passes `search`, the product type in the shop country's language, and up to three products are compared by Total cost only, since a looked-up product has no metrics (category `general_lookup`). Names and prices come only from those pages. Finds are kept in app.sqlite and reused for `[open_catalog] fresh_hours`; each page costs one fetch of the Turn budget. Code: `src/shopperbuddy/open_catalog.py`.

**Turn budget.** `[budget]` limits one turn: tool calls, outside fetches, list items and tokens the model reads, seconds, and `top_shops`. When a limit is hit, the turn ends with the best result so far and "Ask me to continue for more". The client shows **Search more**. This is not an error.

**Progress stream.** `POST /conversations/{id}/messages?progress=true` streams `status`, `partial_result`, `setting_changed`, `setting_suggested`, `token`, `budget_hit` and then one `final` or `error` event. The contract is in [`docs/progress-stream.md`](docs/progress-stream.md). Without the flag the route sends the plain stream of [ADR 0003](docs/adr/0003-sse-stream-format.md).

**Conversation state.** A SQLite checkpointer keeps each conversation. A follow-up that names no new product or need keeps the conversation's goal. If the server stopped during a turn, the next message resumes the lost request. Each turn ends with an **outcome** (`found`, `none`, `question`, `clarify`, `failed` or `interrupted`), and the client picks the mascot from it, never from reply text.

## Tracing (LangSmith)

Tracing is off until `LANGSMITH_API_KEY` is set in `.env` (see `.env.example`). With it, each chat turn sends a trace to the LangSmith project `shopperbuddy`: the graph nodes (the router and its goal), every tool call with its arguments and result, and the model calls. Emails, phone numbers and key-like tokens are redacted before anything leaves the machine, and run metadata is not sent (`src/shopperbuddy/tracing.py`). Open [smith.langchain.com](https://smith.langchain.com), choose the project `shopperbuddy`, and open a run to see the steps. Without a key nothing is sent.

## Page data cache

The Streamlit client keeps the chat list, the Worth a look offers and the suggestions in one small cache (`clients/streamlit/data_cache.py`). The rules:

- Nothing cached yet (first open, restarted client): Buddy and "Getting today's deals…" show while the data loads; on an API error the usual "API is down" message shows there.
- Older than `[cache] deal_fresh_hours` (24 by default): shown at once and refreshed in the background for the next screen.
- A chat turn drops the chat list; a turn that showed a deal, or a saved Settings change, drops the offers too, so the next screen fetches them first.
- Prices older than `[cache] price_stale_days` keep their stale warning on the card.

## Configuration

Developer settings live in `config/shopperbuddy.toml`. To use another file, set `SHOPPERBUDDY_CONFIG=<path>`. Secrets live only in `.env`, which git ignores. Shoppers see neither.

| Block | What it sets |
|---|---|
| `[model]`, `[[model.choices]]` | Default OpenRouter model, base URL, model check timeout, the `start` runner, and the allowed runners (`backend` is `demo`, `openrouter` or `claude_cli`) |
| `[developer]` | `panel = true` shows the model switch in Settings and allows `PUT /models/active` |
| `[agent]` | `iteration_limit` and the system prompt |
| `[open_catalog]` | `enabled` (look products up outside the catalog), `fresh_hours` (reuse a lookup this long) |
| `[budget]` | Per-turn limits: `max_tool_calls`, `max_fetches`, `max_candidates`, `max_tool_tokens`, `turn_timeout_s`, `top_shops` |
| `[paths]` | The two SQLite files, relative to the config file |
| `[pricing]` | When a saving counts as big, and how close a runner-up must be to show |
| `[discovery.default_metrics]` | Which metrics judge a category when the need names none |
| `[tools]` | One switch per tool (15). A tool set to `false` is never offered and never runs. An unknown name stops startup. |
| `[cache]` | How long a cached deal is reused, and when a price gets a stale warning |
| `[trends]`, `[[trends.sources]]` | Trend picker gate and weights, refresh mode, and live sources. Turn a source on (`terms_ok = true`) only after you read that site's terms ([ADR 0005](docs/adr/0005-live-trend-sources.md)). |

| Variable (`.env` or environment) | Effect |
|---|---|
| `OPENROUTER_API_KEY` | Use OpenRouter. Without it, and without the Claude CLI, the Demo model answers. |
| `LANGSMITH_API_KEY` | Turn on LangSmith tracing (project `shopperbuddy`), redacted before it leaves the machine |
| `SHOPPERBUDDY_LIVE=1` | Run the opt-in live-model tests |
| `API_PORT`, `UI_PORT`, `SHOPPERBUDDY_API_URL` | Ports for `scripts/dev.sh`, and the API address the client calls |

To check a model before you rely on it, run `uv run python -m shopperbuddy.model_check`. It makes two small calls (a text reply, then a tool call) and prints `PASS` or `FAIL: <reason>` (for example `FAIL: no_key (no OPENROUTER_API_KEY set ...)`).

## API

All routes are in `src/shopperbuddy/api.py`.

| Route | Purpose |
|---|---|
| `POST /conversations/{id}/messages`, `POST /conversations/{id}/answer` | Send a message or answer a memory question. Replies stream as Server-Sent Events. Add `?progress=true` for the progress stream. |
| `GET /conversations`, `GET /conversations/{id}` | Chat list, and one chat with its messages, open question and last `outcome` |
| `GET /profile`, `PUT /profile` | Assumption level, name, Settings lists, country and currency |
| `GET /settings`, `GET /settings/suggestions` | The agent-editable Settings items, and pending suggestions |
| `POST /settings/suggestions/{id}/accept`, `.../dismiss`, `POST /settings/changes/{id}/undo` | Act on a suggestion, or undo an applied change |
| `GET /memories`, `PATCH /memories/{id}`, `DELETE /memories/{id}` | List, move (**Correction**) or delete remembered facts |
| `GET /suggestions`, `GET /products/{id}`, `GET /trends`, `GET /trends/{id}` | Home starters, one product page, Trend cards |
| `GET /models`, `PUT /models/active` | Runners, and the checked switch |
| `GET /health` | Status and the active model |

## Security

- `guard.py` refuses messages that try to override instructions or ask for the system prompt (422).
- Tool results and remembered facts are untrusted. Steering phrases in tool results become `[removed]`. Facts reach the model as a separate data message, never inside the system prompt.
- The model never writes a price. Product tools are read-only, and each goal sees only its tools.
- Only `src/shopperbuddy/fetching.py` talks to outside sites, during a trend refresh or an open catalog lookup. It allows `https` GET only, refuses private addresses and obeys `robots.txt`.
- The client escapes every string from the API before it draws it.

## Limits

- The catalog is a sample (3 categories, 10 products) and its cards say "Sample data". Live data covers the mydealz trend feed and CHECK24 lookups; a saved deal is reused for 24 hours.
- One local user, no sign-in.
- Memory needs a real model runner; the Demo model does not remember facts.
- The injection guard is a phrase list, not a classifier. Redaction covers traces and logs, not what goes to the model provider.
- The agent does not learn from feedback yet. More in [`docs/reflection.md`](docs/reflection.md).

## Tests and checks

```bash
uv run pytest -q
uv run mypy
```

Tests use a fake chat model, the Demo model and the seeded sample catalog. They never touch the network. The live-model tests are opt-in:

```bash
SHOPPERBUDDY_LIVE=1 uv run pytest -q -m live    # needs OPENROUTER_API_KEY
```

## Design tokens

UI colours come from `design/tokens.json`. To regenerate the theme files after you change a token, run `uv run python scripts/build_theme.py`. Never edit the generated theme files by hand.

## Docs map

| File | What it holds |
|---|---|
| [`intent.md`](intent.md) | What is being built, requirements and decisions |
| [`GLOSSARY.md`](GLOSSARY.md) | Domain terms used in code, tests and this README |
| [`.scratch/`](.scratch/) | The specs (`shopperbuddy-mvp/`, `shopperbuddy-ux/`) and the ticket history, one file per ticket |
| [`docs/adr/`](docs/adr/) | Decisions: API-first backend, price math in code, SSE format, model backends, live trend sources |
| [`docs/progress-stream.md`](docs/progress-stream.md) | The progress stream contract and the turn budget |
| [`docs/reflection.md`](docs/reflection.md) | Known limits and next improvements |
