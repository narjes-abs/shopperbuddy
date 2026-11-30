# Skill history

A running log of which skill was used on this project, in order, what it created or set, and why. It does not record what happened inside a skill run (the questions, answers or reasoning). Its purpose is to let a later builder session (for example poteto-mode) see how the project was set up and pick up from here.

Entry format: skill, what it created or set, why.

## Start here (for the builder)

1. Read `intent.md` first: the goal, requirements, grading criteria and open decisions.
2. Read the original course brief (not in this repo). It wins if it disagrees with `intent.md`.
3. Read `GLOSSARY.md`, `docs/adr/` and `.scratch/<feature>/spec.md` once they exist (created by the steps marked "planned" below).
4. Tickets live in `.scratch/<feature>/issues/`. Work them blockers-first.

## Setup done without a skill

| Order | Action | Created or set | Why |
|---|---|---|---|
| 0.1 | Connected the course repo | `git init`, remote `origin`, local `main` tracking `origin/main` | Submission goes through the course GitHub repo. Nothing has been pushed. |
| 0.2 | Wrote the intent file | `intent.md` (goal, 5 requirements, grading, optional tasks, Sprint 3 concept notes, decisions table) | One place that says what is being built and what "done" means, from the course brief and the Sprint 3 study notes. |
| 0.3 | Enabled the Matt Pocock skills for this project only | `.claude/settings.local.json` (local, not for commit) | The plugin was installed but off globally; enabling it per project avoids touching global settings. |
| 0.4 | Added project hints and graphify rules to `CLAUDE.md` | `## Hints` section; `## graphify` section via `graphify claude install` | Give every session a short map, the key rules (no LLM price math, API-first, fake-model tests, secrets) and graph-first lookups for faster development. |

## Skills used, in order

| # | Skill | Created or set | Why |
|---|---|---|---|
| 1 | `graphify` | `graphify-out/` (`graph.html`, `graph.json`, `GRAPH_REPORT.md`, manifest, cache) | Map the brief (the course brief) into a knowledge graph to see its structure. Low value for now (one document); worth re-running with `--update` once code exists. Can be ignored or kept out of git. |
| 2 | `mattpocock-skills:ask-matt` | Nothing | Chose the path from intent to spec: setup, then grill, then spec, then tickets, then implement. Skipped `/wayfinder` (project is not foggy) and `/triage` (no incoming issues). |
| 3 | `mattpocock-skills:setup-matt-pocock-skills` | `CLAUDE.md` (`## Agent skills` block), `docs/agents/issue-tracker.md`, `docs/agents/triage-labels.md`, `docs/agents/domain.md` | Configure the engineering skills. Chosen: local markdown tracker (`.scratch/<feature>/`) so nothing is posted to the course repo; default triage labels; single-context glossary and ADRs at the repo root. |
| 4 | `mattpocock-skills:grill-with-docs` (runs `grilling` and `domain-modeling`) | `GLOSSARY.md`; `docs/adr/0001-api-first-agent-backend.md`; `docs/adr/0002-price-math-in-code-with-stacking-rules-as-data.md`; `intent.md` section 2 filled and section 9 turned into "Decisions made" | Settled the design tree: purpose (shopper assistant with Discovery and Deal search), Python + LangGraph + FastAPI with Streamlit as first client, data and memory design, 11 tools, security, optional tasks (long-term memory, security guard, LangSmith). Open items are listed at the end of `intent.md`. |
| 5 | `mattpocock-skills:to-spec` | `.scratch/shopperbuddy-mvp/spec.md` (Status: ready-for-agent) | Turned the grilling into a buildable spec: 57 user stories, modules, 11 tools, API contract shape, two test seams (HTTP API with a fake model and seeded catalog; pricing module), and when to add live-model tests. Skipped `/prototype` (no question needed running code). |
| 6 | `graphify` (`--update`) | `graphify-out/` refreshed: 97 nodes, 158 edges, 10 communities | Bring the knowledge graph up to date with the intent, glossary, ADRs, spec and setup docs. |
| 7 | `mattpocock-skills:to-tickets` | `.scratch/shopperbuddy-mvp/issues/01-*.md` to `13-*.md` | Split the spec into 13 tracer-bullet tickets with blocking order. Owner added ticket 01 (UI style and design system, `ready-for-human`) so the look is decided before any UI is built; 02 (pricing module) has no blockers and can start in parallel. |
| 8 | `mattpocock-skills:implement` (ticket 02) with `tdd` and `code-review` | Python project (`pyproject.toml`, uv, pytest, mypy strict), `src/shopperbuddy/pricing.py`, `tests/test_pricing.py` | Built the pricing module first because it has no blockers and holds the money rules (ADR 0002); review fixes applied, deferred items noted in the ticket. |
| 9 | `mattpocock-skills:domain-modeling` | `GLOSSARY.md`: added **Deal** and **Shop benefit** | The pricing module takes deals and shop benefits as inputs; the code review found the terms undefined. |
| 10 | `stack-setup` | Local only (git-ignored): `docs/agents/flow.md`, `.claude/rules/flow-project.md`, `CLAUDE.local.md` (`## Flow` block), `docs/work/`, mode hook in `.claude/settings.json`. Committed: `docs/agents/issue-tracker.md` and `triage-labels.md` updated, `.gitignore` | Tell the flow how this repo works: verify = pytest + mypy, base `main`, no deploy, tracker GitHub issues. The 13 MVP tickets get filed as issues #1 to #13. |
| 11 | `graphify` (`--update`) | `graphify-out/` refreshed: 201 nodes, 365 edges, 22 communities | Bring the graph up to date with the pricing code, tickets, glossary and agent docs. |
| 12 | `my-stack` (P1 Feature, Normal) | Worktree `.claude/worktrees/first-demo`, branch `feat/first-demo`, local task folder `docs/work/2026-11-21-first-demo/` | Build the first working demo (MVP ticket 03 plus the Calm Mint theme from 01) while the owner was away. |
| 13 | `stack-clarify`, `stack-design` | `GLOSSARY.md`: **Conversation**, **Demo model**; ADR 0003 (SSE stream format, Proposed) | Fix the words and the API stream shape before code; FastAPI + SSE + AsyncSqliteSaver picked as a two-way door. |
| 14 | `stack-plan` | 5 local tickets: config/models/graph, streaming API, design tokens, Streamlit client, run script | Thin slices under 400 lines each; plan check passed in round 2. |
| 15 | `stack-build` | `src/shopperbuddy/{config,chat_models,agent,api}.py`, `config/shopperbuddy.toml`, `design/tokens.json`, `scripts/build_theme.py`, `clients/streamlit/`, `scripts/dev.sh`, `README.md`, `.env.example` | One command (`scripts/dev.sh`) runs API + Streamlit; Demo model answers when no key is set. |
| 16 | `stack-verify`, `stack-review` | 48 tests, mypy clean; acceptance 26/26; review ready (R1, R2 fixed; R3 to R6 open, Nice to have) | Fresh evidence and an outside reviewer before the branch ends. |
| 17 | `stack-pr`, `stack-learn` (short) | Branch kept (no push); push and PR commands prepared in the local handoff; `docs/agents/lessons-seen.md` with 6 lessons | Owner asleep: remote writes wait for the owner; mistakes logged so a repeat becomes a proposal. |
| 18 | `my-stack` (P1 Feature, Normal), `stack-clarify`, `stack-design`, `stack-plan`, `stack-build` | Branch `feat/flow-screens`: sample catalog, result cards, profile store, `deal_search` and `discover` tools, Demo model routing, `result` SSE event and `/profile`, cards and dialogs in Streamlit; `GLOSSARY.md`: Sample catalog, Result card, Compare grid, Quick question | Owner liked the phone flow draft and asked for all of it; built on sample data so it runs without a key. |
| 19 | `stack-verify`, `stack-review`, `stack-pr`, `stack-learn` (short) | 143 tests, mypy clean, acceptance 59/61 (2 n/a), no security findings; review ready in round 2 (R1 to R3 fixed, R4 open); branch kept, push and PR commands in the local handoff; 3 lines in `docs/agents/lessons-seen.md`, 1 proposal | Fresh evidence and an outside reviewer before the branch ends; remote writes wait for the owner. |
| 20 | `my-stack` (P1 Feature, Normal, UI), `stack-plan`, `stack-build` | Branch `feat/grumbles`: enum-driven mascot module `clients/streamlit/mascot/` (`MascotState`, SVG, CSS, `controller.js`), `mascot_feed.py` (events to states), mascot tokens, `status` and `none` stream events, `saving`/`big_saving` on the deal card, reference page loading the module, spec "Architecture" section, local tickets 14 to 19 | Build the closed Grumbles design; owner asked for one scoped module driven by an enum and approved the stream and deal-card gaps. |
| 21 | `stack-verify`, `stack-review`, `stack-pr`, `stack-learn` (short) | 224 tests, mypy clean, all acceptance lines mapped, 4/4 red checks, no security findings; review ready in round 2 (M1 fixed; S1 and N1 to N4 open); branch kept, push and PR commands in the local handoff; 5 lines in `docs/agents/lessons-seen.md`, 2 proposals | Fresh evidence and an outside reviewer before the branch ends; remote writes wait for the owner. |
| 22 | `stack-clarify`, `stack-design`, `stack-plan` (UX spec) | `.scratch/shopperbuddy-ux/` (`spec.md`, `decisions.md`, `merge-notes.md`, 28 tickets UX 01 to 26), decisions on the owner's UI ideas | Turn the owner's UI ideas and references into decided, ticketed work; course requirements first, live sources only under robots and terms. Doc follow-ups applied in F0. |
| 23 | `my-stack` (away run, parallel lanes) | UX 05 to 24 built, MVP 08 to 19 built, F1, README and `docs/reflection.md`; final review fixed | Build the UX tickets in Ticket Map order and finish the course must-haves (intent.md sections 3 and 4), with batch reviews and parallel worktree lanes. |
| 24 | `poteto-mode` (Investigation, then Feature) | ADR 0006, `snapshot.py`, `scripts/snapshot_deals.py`, `[[snapshot.sources]]`, `/health` `catalog_version` | Owner asked for static German deal data from idealo, mydealz and Google; only mydealz RSS is allowed, so only that was built. |
| 25 | `poteto-mode` (Feature, owner decision) | mydealz search source per catalog product, `[snapshot]` fetch budget, new drop reasons, RFC 9309 robots matching with an `ignore_robots` owner switch, ADR 0006 update | Owner accepted the ban risk and asked for all three sites with hard limits; idealo (403) and Google (CAPTCHA) blocked, so only mydealz was built. |
| 26 | `poteto-mode` (Feature, owner request) | CHECK24 price source, TopCashback and PAYBACK cashback sources, source `role`, `Catalog.cashback_for`, `snapshot_pages.py` | Owner asked for CHECK24 and per-shop cashback rates tagged by role; Shoop (challenge) and the benefit portals (login) were not built. |

## Planned next (not done yet)

| # | Skill | Will create | Why |
|---|---|---|---|
| 8 | `/implement` per ticket, with `/tdd`, then `/code-review` | The app code, tests, README | Build and review. The brief estimates 18 hours, so expect several sessions. |

## How to keep this file current

After every skill run on this project, add one row to "Skills used, in order" (next number, skill, what it created or set, why) and move it out of "Planned next". Keep it short. Do not paste the conversation.
