# 03: Walking skeleton

**What to build:** A shopper opens the Streamlit app, types a message and sees a streamed reply from the agent, styled with the design system. The reply comes through the HTTP API from a LangGraph graph, and the conversation survives a restart (short-term memory). Developer settings come from the config file and keys from `.env`.

**Blocked by:** 01

**Status:** ready-for-agent (built on branch `feat/first-demo`, reviewed ready; closes when that branch lands)

- [x] Python 3.12 project managed with `uv`; `.env.example` lists key names only
- [x] Config file holds model name, prompts and iteration limit
- [x] HTTP API accepts a message on a conversation and streams the reply
- [x] Streamlit talks only to the API (ADR 0001) and uses the design tokens
- [x] Conversation history persists in the threads SQLite file
- [x] API-seam test harness runs with a fake chat model, no network
