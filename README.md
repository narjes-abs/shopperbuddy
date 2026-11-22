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
| `src/shopperbuddy/` | The backend: `config.py` (settings), `chat_models.py` (real or Demo model), `agent.py` (LangGraph graph with tools), `tools.py` (deal_search, discover), `deals.py` and `pricing.py` (total cost, no LLM math), `catalog.py` and `sample_catalog.json`, `cards.py` (result cards), `profile.py` (shopper profile in `data/app.sqlite`), `api.py` (HTTP API, streams replies as Server-Sent Events) |
| `clients/streamlit/` | The Streamlit client; it only calls the API (ADR 0001). `mascot/` is Buddy, the mascot (driven only by a `MascotState`); `mascot_feed.py` maps stream events to states |
| `config/shopperbuddy.toml` | Developer settings: model name, system prompt, iteration limit, file paths |
| `design/tokens.json` | Calm Mint design tokens; `uv run python scripts/build_theme.py` regenerates the Streamlit theme |
| `docs/adr/` | Decisions; `docs/design/` style options, flow draft and the Buddy reference page (serve the repo root: `uv run python -m http.server 8765`) |

## API

| Method | Path | Returns |
|---|---|---|
| `POST` | `/conversations/{id}/messages` with `{"text": "..."}` | `text/event-stream`: one `status` event (`{"phase": "searching"}`) when a tool starts, a `result` event per result card (JSON, or `type: "none"` when nothing matched), then `token` events, then `done` (or `error`) |
| `GET` | `/conversations/{id}` | the conversation's items `{role, text, card}` (cards come back with `text` "") |
| `GET` | `/profile` | assumption level, held discounts, `available_benefits`, country and currency |
| `PUT` | `/profile` | any of `assumption_level` (1 to 5), `held_benefit_ids`, `benefits_answered`; unknown ids give 422 |
| `GET` | `/health` | `{"status": "ok", "model": "demo" \| "openrouter"}` |

## Verify

```bash
uv run pytest -q
uv run mypy
```

Tests use a fake chat model and never touch the network.
