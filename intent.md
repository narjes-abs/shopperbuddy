# Intent: Sprint 3 AI Agent Project

This file says what is being built, why, and what "done" means. Read it before changing anything in this repo. It does not describe how the code works; the code and README do that.

Source of truth for the task: `135.md` (the Sprint 3 project brief). If this file and `135.md` disagree, `135.md` wins.

## 1. Goal

Design and build an app with an AI agent on the backend that solves a real problem for real users. The domain, tools and architecture are my choice. The project is graded on the repo and a live review, so every design choice must be explainable.

- Estimated effort: 18 hours.
- Intended editor: VS Code.
- Stack from the brief: Python or TypeScript, LangGraph / LangChain, OpenAI API (others optional), Streamlit or Next.js for the UI.
- It may double as a portfolio project.

## 2. Agent purpose

The brief requires a clear purpose, why it is useful, and the target users. Decided in the grilling session.

- Agent: ShopperBuddy, an AI shopping assistant (terms in `GLOSSARY.md`).
- Problem it solves: shoppers face too many products and hidden savings (cashback, coupons, points), so the real best choice and the real cheapest total cost are hard to see.
- Target users: everyday online shoppers who want a decision without doing the comparison work.
- Two jobs: **Discovery** (shopper names a need; the agent narrows what is good using default and dynamic metrics) and **Deal search** (shopper picks a product; the agent finds where to buy it for the lowest total cost, using the benefits the shopper holds).
- Why an agent and not plain prompting or RAG: the next step depends on what it finds (stale price, missing coupon, ambiguous preference), and it must decide when to ask or stop.

## 3. Required deliverables (must all be met)

1. Agent purpose: clear purpose, why it is useful, target users.
2. Core functionality: the main features work, the primary tasks are done well, user interaction is included.
3. User interface: user-friendly and intuitive, covers all functionality.
4. Technical implementation: suitable tools and libraries, proper error handling, handles real-world usage.
5. Documentation: how to use the agent, examples of common use cases, explanation of technical decisions.

## 4. How it will be graded

- Problem definition: a well-defined problem, and I can explain how the app addresses it.
- Core concepts: how agents work, differences between agent types, function calling explained clearly, good code organisation, error scenarios and edge cases identified.
- Technical implementation: a front-end library used well, a relevant knowledge base for the domain if applicable, appropriate security considerations.
- Reflection and improvement: I understand the app's weaknesses, can suggest improvements, and know when to use prompt engineering, RAG or agents.
- Bonus (maximum points): at least 2 medium and 1 hard optional task.

## 5. Optional tasks (pick after the core works)

Target for full marks: 2 medium + 1 hard. Choose from this list, only once the required deliverables work.

Easy
- Ask an LLM to critique the solution (usability, security, prompt engineering).
- Agent personality (formal, friendly, concise).
- User can pick the LLM.
- User-tunable OpenAI settings (temperature, max tokens).
- Interactive help or guide chatbot.

Medium
- Show token usage and cost.
- Long-term or short-term memory in LangChain/LangGraph.
- One more function tool that calls an external API.
- User authentication and personalisation.
- Feedback loop: users rate responses and the ratings improve the agent.
- 2 extra function tools (5 total) with a UI to enable or disable them, plus a plugin system.
- Multi-model support (OpenAI, Anthropic, etc.).
- At least one security guard against misuse; keep developer settings (model, system prompt) separate from the user experience.

Hard
- Agentic RAG.
- LLM observability (LangSmith, Langfuse or similar).
- AI evaluation report (Ragas or DeepEval).
- Agent that learns from user feedback.
- Integration with external data sources (APIs or websites).

Chosen optional tasks: medium = long-term memory, security guard (with developer settings kept in a config file, not in the app); hard = LangSmith observability.

## 6. Constraints and rules

- Submit through the GitHub repository created for the course (this repo's `origin`). Push only when I say so.
- Code and docs must be generic: no secrets, API keys, personal data or machine-specific paths committed. Keys go in environment variables; ship an `.env.example`.
- Set a maximum iteration limit on the agent loop to prevent runaway loops.
- Put security logic in code or middleware, not only in prompts (prompts are fragile).
- Optional tasks come only after the required deliverables work.

## 7. Concepts from Sprint 3 to apply and be able to explain

Short reference from my study notes (the "AI Roadmap" page, Sprint 3, parts 1 to 5). Use it to keep the design consistent with what I was taught.

### Agents (part 1)
- An agent is an LLM plus state plus tools, inside a loop that observes, decides, acts and updates state, until a stopping condition.
- ReAct = Reason + Act: Thought, Action (tool call), Observation, repeat. Outputs are a final answer, a request for missing info, or escalation to a human.
- Function calling is a capability (the model emits a structured tool request). An agent is a system design (a loop with state, tool execution and stopping rules). If the developer fixes the next step, it is a pipeline; if the next step is chosen from observations, it is an agent.
- Agentic RAG: retrieval becomes a tool the agent decides to use (whether, how often, with which query), instead of one mandatory step.
- Architecture spectrum: simple reflex, model-based reflex, goal-based (ReAct), learning, utility-based, multi-agent. The sprint focuses on goal-based and multi-agent.
- Risks: runaway loops, unpredictable behaviour, stale tool data cascading, security and privacy with tool access, low transparency. Mitigate with iteration limits, guardrails and tracing (LangSmith).

### State, tools and middleware (part 2)
- Three pillars of production agents: agent state, tool state access, middleware.
- Agent state is structured data per conversation thread (cart, findings, preferences), beyond message history. Extend `AgentState`; it persists per `thread_id` through a checkpointer.
- Tools read state through a hidden `ToolRuntime` parameter (`runtime.state["field"]`) and write by returning `Command(update={...})`. Context (`runtime.context`) is immutable config; state changes.
- Middleware has six hooks: `before_agent`, `before_model`, `wrap_model_call`, `wrap_tool_call`, `after_model`, `after_agent`. Pattern: inspect, decide, modify. Order: `before_*` first to last, `wrap_*` nested, `after_*` last to first.
- Built-in middleware: `SummarizationMiddleware`, `HumanInTheLoopMiddleware`, `PIIMiddleware`. Typical custom uses: input validation, tool authorisation, error handling.

### LangGraph (part 3)
- `create_agent` is built on LangGraph and covers most use cases. Drop to LangGraph for custom control flow, branching, fine-grained state, or human-in-the-loop at specific steps.
- A LangGraph app is state (schema plus reducers), nodes (functions that update state) and edges (fixed or conditional), from `START` to `END`. Graphs can loop, for example tools back to assistant.
- Reducers decide how updates merge (`add_messages`, `operator.add`). Checkpointers with `thread_id` give short-term memory. Trimming changes what the model sees, not what is stored.
- Example where `create_agent` is not enough: knowledge base check, then premium check, then human support or self-service. This needs conditional edges.

### Memory and human-in-the-loop (part 4)
- Short-term memory: one session, the checkpointer's per-thread history. Long-term memory: across sessions, in databases, vector stores or files, shared across threads.
- Long-term memory ABCs: Acquire (collect and embed), Build (store with metadata such as timestamps and tags), Connect (retrieve relevant memories into new tasks).
- Course exercise pattern: `SqliteSaver` keeps per-thread chat, a `remember` tool writes cross-thread facts to a separate SQLite database, and the agent is rebuilt each turn so new facts reach the prompt. UI in Streamlit.
- Human-in-the-loop: the agent works, flags uncertainty, a human approves, edits or rejects, and feedback improves the agent. Costs: bias, poor scalability, inconsistent quality, privacy risk, dependence on human availability.

### Harnesses and current technologies (part 5)
- A harness is the "body" around the model: context management, state persistence and recovery, tool execution and validation, human-in-the-loop protocols, infrastructure-level security.
- Reliability patterns worth copying: doom-loop detection after 3 identical calls, tool-name repair, a cap on batched tool calls, least-privilege permissions per agent.
- Choose models by cost and success on my own representative tests, not by leaderboard rank or token price. Keep those evals for later model changes.

## 8. Review preparation

Be ready to explain in the review:
- the problem, the users, and why an agent fits;
- how the agent loop works in my code, and how it differs from a pipeline;
- how function calling is implemented;
- where state, memory and middleware live;
- error scenarios and edge cases, and how they are handled;
- security considerations and what I would improve next;
- when I would use prompt engineering, RAG or an agent instead.

## 9. Decisions made

Decided in the `/grill-with-docs` session. Every row comes from `135.md` (requirements and grading criteria).

### Required decisions

| # | Decide | Decision |
|---|---|---|
| 1 | Purpose | Shopper assistant that helps decide what to buy and where to buy it cheapest (section 2) |
| 2 | Target users | Everyday online shoppers |
| 3 | Core features | Discovery with default and dynamic metrics; Deal search over offers, deals and shop benefits; minimal results with a "How?" button that shows the steps and calculation; a shopper-set **assumption level** slider for how readily the agent trusts what it inferred (a later correction can move a memory to a different scope) |
| 4 | UI framework | Streamlit as the first client of an HTTP API; Flutter, React Native, native iOS or Tauri can replace it later (see `docs/adr/0001-api-first-agent-backend.md`). Tauri stays a possible later client. |
| 5 | Language and libraries | Python, LangChain + LangGraph, FastAPI backend; models through OpenRouter with the OpenAI-compatible client; Sprint 3 topics first, older Sprint 2 material only where Sprint 3 has nothing new |
| 6 | Tools (function calls) | 15 small single-purpose tools, each switchable in `[tools]` in the config file: `search_products`, `get_product`, `get_offers`, `get_price_history`, `get_deals`, `get_shop_benefits`, `get_trend`, `deal_search`, `compute_total_cost` (plain code), `get_cached_deal`, `save_deal`, `recall`, `remember`, `move_memory`, `update_setting` (`recall` and `remember` take scope and confidence). |
| 7 | Agent type | A router sends each request to a goal-based ReAct agent (Discovery or Deal search); memory lets the agent improve over time |
| 8 | Error handling and edge cases | Never invent a product or price; show the date on every price; say plainly when nothing matches or data is stale; stop politely when a tool fails; test no match, stale price, tool failure, clashing coupons |
| 9 | Security | Middleware for input validation, PII redaction, untrusted catalog text, read-only product tools, scoped memory writes, iteration limit; no login anywhere; API keys only in `.env` |
| 10 | Knowledge base | Local sample catalog: products, shops, offers, price history, deals, benefit rules with stacking rules as data (see `docs/adr/0002-price-math-in-code-with-stacking-rules-as-data.md`) |
| 11 | Why an agent, not just prompting or RAG | See section 2 |
| 12 | Documentation | README with how to run and example conversations for both modes; `GLOSSARY.md` and `docs/adr/` as the technical decisions; a "known limits and next improvements" section |

### Optional tasks

| Goal | Decision |
|---|---|
| 2 medium tasks | Long-term memory; security guard with developer settings (model, prompts, tool toggles, iteration limit) in a config file plus `.env`, with a developer panel that is off by default |
| 1 hard task | LangSmith observability |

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
