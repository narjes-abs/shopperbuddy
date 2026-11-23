# ShopperBuddy

An AI shopping assistant that helps a shopper decide what to buy and where to buy it for the lowest real total cost: price, delivery, fees and the discounts the shopper actually holds. A LangGraph agent runs behind an HTTP API; Streamlit is the first client.

## Run the demo

```bash
uv sync
cp .env.example .env        # optional: add OPENROUTER_API_KEY for real answers
scripts/dev.sh
```

Then open http://localhost:8501.

Without a key the app uses the **Demo model**: it routes to the same tools by fixed rules, so the whole flow works on the **sample catalog** (invented prices, labelled "Sample data"). Try the two starters:

- **Best price for a product** ("Best price for Sony WH-1000XM5, delivered by Friday"): a quick question about your discounts, then a deal card with the total cost, the shop, the arrival day and "How is this calculated?".
- **Help me choose** ("Headphones for flights under €300"): a compare grid with the best fit marked and "Details" per product.

The ⚙ button opens Settings: the assumption level (4 or 5 skips the discount question) and the discounts the app remembers.

Streamlit reloads `app.py` on save but keeps other modules (such as `api_client.py`) in memory: after changing one, stop `scripts/dev.sh` with Ctrl+C and start it again.

Conversations survive a restart: they are stored in `data/threads.sqlite`, and the page URL (`?c=<id>`) reopens the same conversation.

## Project layout

| Path | What |
|---|---|
| `src/shopperbuddy/` | The backend: `config.py` (settings), `model_check.py` (the model check), `models.py` (allow-list and checked switch), `chat_models.py` (real or Demo model), `agent.py` (LangGraph graph: a router picks Deal search, Discovery or a clarifying question, then a tool agent for that goal; `graph.get_graph().draw_mermaid()` draws it), `tools.py` (get_product, get_cached_deal, get_offers, get_price_history, get_deals, get_shop_benefits, compute_total_cost, save_deal, search_products, deal_search), `deal_cache.py` (cached deals and price history in `data/app.sqlite`; `[cache]` in the config sets the window), `deals.py` and `pricing.py` (total cost, no LLM math), `catalog.py` and `sample_catalog.json`, `suggestions.py` (the Home chips), `cards.py` (result cards), `profile.py` (shopper profile in `data/app.sqlite`), `conversations.py` (the conversation index in the same file), `api.py` (HTTP API, streams replies as Server-Sent Events) |
| `clients/streamlit/` | The Streamlit client; it only calls the API (ADR 0001). `mascot/` is Buddy, the mascot (driven only by a `MascotState`); `mascot_feed.py` maps stream events to states |
| `config/shopperbuddy.toml` | Developer settings: model name, system prompt, iteration limit, file paths |
| `design/tokens.json` | Calm Mint design tokens; `uv run python scripts/build_theme.py` regenerates the Streamlit theme |
| `docs/adr/` | Decisions; `docs/design/` style options, flow draft and the Buddy reference page (serve the repo root: `uv run python -m http.server 8765`) |

## API

| Method | Path | Returns |
|---|---|---|
| `POST` | `/conversations/{id}/messages` with `{"text": "..."}` | `text/event-stream`: one `status` event (`{"phase": "searching"}`) when a tool starts, a `result` event per result card (JSON, or `type: "none"` when nothing matched), then `token` events, then `done` (or `error`) |
| `GET` | `/conversations?limit=` | the newest conversations first `{id, title, updated_at, last_result, about}`; `limit` 1 to 50 (default 20), else 422 |
| `GET` | `/conversations/{id}` | the conversation's items `{role, text, card}` (cards come back with `text` ""), and `pending_question`: the open quick question card, else null |
| `POST` | `/conversations/{id}/answer` with `{"choice": "<choice id>"}` | answers the open quick question (card `kind: "memory"`, `assumed` says what was assumed, `choices: [{id, label}]` with ids `profile`, `category`, `product` or `skip`) and streams the rest of the reply like `/messages`; no open question 409, a choice not offered 422. Sending a choice's label as a message does the same; any other message closes the question unsaved |
| `GET` | `/suggestions` | the Home chips `{suggestions: [{id, label, text}]}`, at most 4, built from the catalog and the profile: one Deal search example (the product with the largest saving), then one `Help me choose <category>` per category, largest first; `label` equals `text`; an item over 40 characters is left out |
| `GET` | `/products/{id}` | one catalog product for today's profile: `{product, deal, offers, benefits, prompts}`; every shop with its total cost (cheapest first), each deal or discount that applies with `held` and `applied`; unknown id 404, an id that is not `[a-z0-9-]{1,64}` 422 |
| `GET` | `/profile` | assumption level, held discounts, `available_benefits`, country and currency |
| `PUT` | `/profile` | any of `assumption_level` (1 ask first, 3 balanced, 5 just pick; 2 and 4 in between; the client's field, 422 outside 1 to 5). The assistant asks one quick question instead of saving a fact whose confidence is below 0.8, 0.6, 0.4, 0.2 or 0.0 for levels 1 to 5. Also any of, `held_benefit_ids`, `benefits_answered`; unknown ids give 422 |
| `GET` | `/memories` | remembered facts `{items: [{id, scope, subject, text, confidence, saved_at}]}` |
| `PATCH` | `/memories/{id}` with `{"scope", "subject"}` | a correction: moves the memory to another scope (`subject` is the category or product id, empty for profile); same fact there already: merged; 404 unknown id, 422 unknown subject |
| `DELETE` | `/memories/{id}` | deletes it from memory, not from past chats; 204, or 404 |
| `GET` | `/models` | `{active: {id, label, backend}, choices: [...], panel}`; `choices` is empty unless `[developer] panel = true` |
| `PUT` | `/models/active` with `{"id": "..."}` | switches the model after the model check passes: 200 `{active, check}`, 409 the failed check, 404 id not on the list, 403 panel off |
| `GET` | `/health` | `{"status": "ok", "model": "demo" \| "openrouter", "model_id": "..."}` |

## Switch the model

List the allowed models under `[[model.choices]]` in `config/shopperbuddy.toml` (`id`, `label`, `backend` of `demo` or `openrouter`) and set `panel = true` under `[developer]`. Then `curl -X PUT localhost:8000/models/active -H 'content-type: application/json' -d '{"id": "demo"}'` switches without a restart. The switch lasts until the API restarts; the config file sets the default.

## Check the model

```bash
uv run python -m shopperbuddy.model_check
```

Run it before you rely on a model and before the live-model suite. It makes two small model calls (a text reply, then a tool call) and prints one line per probe, then `PASS` or `FAIL: <reason>`. Exit code 0 means pass. It needs `OPENROUTER_API_KEY` and never prints it. Each probe may take `[model] check_timeout_s` seconds (default 15). Reasons:

| Reason | Meaning |
|---|---|
| `ok` | Both probes passed |
| `no_key` | No `OPENROUTER_API_KEY`; nothing was called |
| `unauthorized` | The key was refused (401) |
| `no_credit` | The account has no credit (402) |
| `unknown_model` | The model name is not known (404) |
| `rate_limited` | Too many requests (429) |
| `timeout` | A probe took longer than `check_timeout_s` |
| `no_text` | The model answered with an empty reply |
| `no_tool_call` | The model did not call the `ping` tool, so it could not search |
| `error` | Any other failure; the message is not shown because it may echo the key |

## Tool switches and LangSmith tracing

- **Tool switches:** the `[tools]` table in `config/shopperbuddy.toml` has one flag per tool (all `true`). A tool set to `false` is not offered to the model and never runs, even if the model asks for it. A name that is not a tool stops startup with an error naming `tools.<name>`. The Demo model does not adapt: switching off a tool it needs (such as `get_product`) ends its flow with the no-match reply.
- **LangSmith tracing:** off by default. It is on only when `LANGSMITH_API_KEY` is set in the environment or `.env` (no other LangSmith variable switches it on). A trace shows the router and its goal, each tool call with its result, and the model calls, in the project `shopperbuddy`. Emails, phone numbers and key-like tokens are replaced before anything is sent, and run metadata is not sent. Tests never trace.

## Live-model tests

`tests/test_live_model.py` runs a Deal search, a Discovery and a no-match conversation against the real model through OpenRouter. It checks behaviour, not wording: the total comes from code, the reply invents no price, a deal shows its arrival date, a list holds only catalog products. It is skipped by default (no network, no key needed), so `uv run pytest -q` stays offline. Run it on demand, for example before a milestone, after a prompt or model change, and before the review; it costs a few model calls:

```bash
uv run python -m shopperbuddy.model_check          # first: PASS means the key and model work
SHOPPERBUDDY_LIVE=1 uv run pytest -q -m live       # needs OPENROUTER_API_KEY (environment or .env)
```

Without `SHOPPERBUDDY_LIVE=1` or without the key the tests are skipped and the reason says which. The key is never printed. A model can fail a check on a good day and pass it on the next; run a failing test twice before changing the prompt.

## Verify

```bash
uv run pytest -q
uv run mypy
```

Tests use a fake chat model and never touch the network.
