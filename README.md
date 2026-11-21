# ShopperBuddy

An AI shopping assistant that helps a shopper decide what to buy and where to buy it for the lowest real total cost: price, delivery, fees and the discounts the shopper actually holds. A LangGraph agent runs behind an HTTP API; Streamlit is the first client.

## Run the demo

```bash
uv sync
cp .env.example .env        # optional: add OPENROUTER_API_KEY for real answers
scripts/dev.sh
```

Then open http://localhost:8501.

Without a key the app uses the **Demo model**: it streams a fixed reply so the whole path (client → API → agent → memory) can be seen working. It never names products or prices.

Streamlit reloads `app.py` on save but keeps other modules (such as `api_client.py`) in memory: after changing one, stop `scripts/dev.sh` with Ctrl+C and start it again.

Conversations survive a restart: they are stored in `data/threads.sqlite`, and the page URL (`?c=<id>`) reopens the same conversation.

## Project layout

| Path | What |
|---|---|
| `src/shopperbuddy/` | The backend: `config.py` (settings), `chat_models.py` (real or Demo model), `agent.py` (LangGraph graph), `api.py` (HTTP API, streams replies as Server-Sent Events), `pricing.py` (total cost, no LLM math) |
| `clients/streamlit/` | The Streamlit client; it only calls the API (ADR 0001) |
| `config/shopperbuddy.toml` | Developer settings: model name, system prompt, iteration limit, file paths |
| `design/tokens.json` | Calm Mint design tokens; `uv run python scripts/build_theme.py` regenerates the Streamlit theme |
| `docs/adr/` | Decisions; `docs/design/` style options and flow draft |

## API

| Method | Path | Returns |
|---|---|---|
| `POST` | `/conversations/{id}/messages` with `{"text": "..."}` | `text/event-stream`: `token` events, then `done` (or `error`) |
| `GET` | `/conversations/{id}` | the conversation's messages |
| `GET` | `/health` | `{"status": "ok", "model": "demo" \| "openrouter"}` |

## Verify

```bash
uv run pytest -q
uv run mypy
```

Tests use a fake chat model and never touch the network.
