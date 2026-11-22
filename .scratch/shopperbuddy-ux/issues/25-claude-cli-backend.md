# 25: Claude CLI backend

**What to build:** A third model backend: Claude through the signed-in Claude CLI on the developer's machine. It is a chat model like the Demo model that asks the CLI for strict JSON and turns it into text or tool calls, so LangGraph still runs the tools, the iteration limit and the checks. It is an entry on the UX 07 allow-list and must pass the UX 06 model check before a switch.

**Blocked by:** 07 (and through it 06).

**Status:** needs-info. Parked on 2026-11-22: not in this submission (`decisions.md`). A Claude model can be named in the allow-list through OpenRouter. If the owner reopens this, the answers below are still needed.

**Door:** none. No public API shape changes; `backend` gains the value `claude_cli` in the config allow-list, `GET /models` and `/health`.

**Spec:** stories 43, 44, 45, 50; Model Backend Switch, "Backends", "Check it works first", "Switching"; Testing Decisions, seam 7; Open Questions 5. **Links:** UX 06, UX 07 (the ADR on model backends gains a section), MVP 12 (live checks stay opt-in).

## Needs from the owner

1. Open Question 5: yes or no. A no closes this ticket as wontfix; the allow-list can name a Claude model through OpenRouter instead.
2. The owner's check that the CLI's terms allow a personal sign-in to serve as an app's model.
3. Two hand checks on the owner's machine (they cannot run in CI):
   - `claude -p "Say ok" --output-format json` prints a JSON object with a `result` field "ok".
   - With the CLI choice active, `uv run python -m shopperbuddy.model_check` prints `PASS`.

## Rules

- Files: new `src/shopperbuddy/claude_cli.py` (`ClaudeCliChatModel`), `src/shopperbuddy/chat_models.py` (build it for `backend = "claude_cli"`), the UX 07 registry, `config/shopperbuddy.toml` (one commented allow-list example), the UX 07 ADR (a section on this backend), `README.md`.
- Seams: seam 7. The model takes an injected runner (argv and stdin in, exit code and stdout out). Tests pass a fake runner; no test starts the CLI.
- Tests: new `tests/test_claude_cli.py`.
- The real runner starts `claude -p --output-format json` as a child process with an argument list (no shell), the prompt on stdin, `--model` from the allow-list id, the system prompt with the tool schemas and the reply contract, and the CLI's own tools turned off (the exact flag is checked against `claude --help` of the installed version and pinned in a test of the argument list). A timeout from `[model] check_timeout_s` for the check; a turn timeout from config with a default.
- Reply contract: the CLI's `result` text must be JSON, either `{"text": "…"}` or `{"tool_calls": [{"name": "…", "args": {…}}]}`. Tool names must be among the tools offered. Invalid JSON or an unknown tool: one retry with a short correction message, then an error, which the agent turns into the one safe error event that exists.
- History: each call sends the conversation as one prompt; LangGraph keeps the history. No CLI session is resumed, so a conversation carries on across a switch.
- No streaming: the reply comes as one chunk.
- Check reasons (UX 06): CLI not found or not signed in maps to `unauthorized` or `error` (see the spec gap reported with this ticket), a timeout to `timeout`, no tool call to `no_tool_call`.
- Nothing personal is added to the prompt: the display name stays out (UX 14), and the CLI's output is never logged in full.

## Existing tests this changes

None. `test_no_key_gives_demo_model`, `test_key_gives_openrouter_model` and `test_health_reports_the_model_kind` stay green: the default stays as today.

## Acceptance once answered

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: a fake runner answering `{"result": "{\"text\": \"ok\"}"}` gives an AI message with content "ok".
- [ ] Unit: a fake runner answering a `tool_calls` reply for `deal_search` with `{"product": "Sony WH-1000XM5"}` gives an AI message with one tool call of that name and args.
- [ ] Unit: invalid JSON once, then a valid reply, gives the valid reply; invalid twice raises, and an API turn with that model ends in the one safe error event.
- [ ] Unit: a tool name that was not offered counts as invalid.
- [ ] Unit: the argument list starts with `claude`, holds `-p` and `--output-format json`, holds the allow-list model id, holds the flag that turns the CLI's own tools off, and is passed without a shell.
- [ ] Unit: the UX 06 check with a fake runner that answers text and a `ping` tool call passes; one that answers text only fails with `no_tool_call`; one that times out fails with `timeout`.
- [ ] API: with the CLI choice on the allow-list and a fake runner, `PUT /models/active` switches and `/health` reports its `model_id`.
- [ ] Command (by hand, owner's machine): `claude -p "Say ok" --output-format json` prints JSON with `result` "ok".
- [ ] Command (by hand, owner's machine): `uv run python -m shopperbuddy.model_check` with the CLI choice active prints `PASS` and exits 0.

## Look at by eye (evidence, not acceptance)

No screen changes. In a hand demo, a turn on the CLI backend shows the deal card as on OpenRouter, and the header shows no "Demo" chip.

## Size

About 250 changed lines.
