## Start here

Read `intent.md` first: what is being built, requirements, grading, open decisions. Every skill should use it as the starting point. Source brief: the Sprint 3 course brief (not part of this repository).

## Hints

- Map: spec `.scratch/shopperbuddy-mvp/spec.md`, tickets `.scratch/shopperbuddy-mvp/issues/`, terms `GLOSSARY.md`, decisions `docs/adr/`, history `docs/skill-history.md`.
- Use glossary terms in code and tests (Shopper, Offer, Deal search, Total cost, Memory scope...).
- Python 3.12 via `uv` (system Python is 3.9, too old for LangChain). LangGraph is the core; Sprint 3 techniques first.
- Never let the LLM do price math or invent products/prices; total cost comes from the pricing module (ADR 0002).
- Agent sits behind the HTTP API; Streamlit only calls the API (ADR 0001).
- Tests: fake chat model + seeded sample catalog by default; live-model tests are opt-in.
- Run the demo: `scripts/dev.sh` (API :8000, Streamlit :8501). UI colours come from `design/tokens.json`; regenerate with `uv run python scripts/build_theme.py`, never edit the generated theme files.
- Secrets only in `.env` (never committed); developer settings in the config file, never in the app.
- No push, PR or other remote write without the owner's yes.
- A ticket that changes what the Streamlit client draws ends with screenshots of its screens at phone width (420 px), light and dark, looked at by eye before Done. AppTest checks text, not layout.
- A Streamlit UI change is not Done until a headless-browser run of the real page shows it: AppTest runs no JavaScript and no sanitizer, and the browser can merge quick updates within one run. Save the screenshot or state log under the task's `evidence/`.

## Skill history

After every skill run, append one row to `docs/skill-history.md` (skill, what it created or set, why; not run details).

## Agent skills

### Issue tracker

GitHub issues on `origin` (new tickets). The 20 MVP tickets and 28 UX tickets are local files under `.scratch/<feature>/issues/`. See `docs/agents/issue-tracker.md`.

### Triage labels

Default five-role vocabulary (needs-triage, needs-info, ready-for-agent, ready-for-human, wontfix). See `docs/agents/triage-labels.md`.

### Domain docs

Single-context: one GLOSSARY.md and docs/adr/ at the repo root. See `docs/agents/domain.md`.

## graphify

This project has a knowledge graph at graphify-out/ with god nodes, community structure, and cross-file relationships.

Rules:
- For codebase questions, first run `graphify query "<question>"` when graphify-out/graph.json exists. Use `graphify path "<A>" "<B>"` for relationships and `graphify explain "<concept>"` for focused concepts. These return a scoped subgraph, usually much smaller than GRAPH_REPORT.md or raw grep output.
- If graphify-out/wiki/index.md exists, use it for broad navigation instead of raw source browsing.
- Read graphify-out/GRAPH_REPORT.md only for broad architecture review or when query/path/explain do not surface enough context.
- After modifying code, run `graphify update .` to keep the graph current (AST-only, no API cost).
- After changing docs (not code), run `/graphify --update`; `graphify update .` only re-reads code.
