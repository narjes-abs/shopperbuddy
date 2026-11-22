# 06: Model check

**What to build:** One command tells the developer whether the configured model answers and can call tools, before anything is built on it. The same check, as a function, is what UX 07 runs before every switch.

**Blocked by:** None. Base for every ticket here: `feat/grumbles` landed.

**Status:** ready-for-agent

**Door:** None. A new module and a command; no endpoint, no table. The command makes two small paid model calls, and only when the developer runs it.

**Spec:** stories 43, 50; Model Backend Switch, "Check it works first"; Data Shapes, "Models" (check result); caching table, "Model check". **Links:** MVP 12 (the live-model suite) runs after this check passes.

## Rules

- New `src/shopperbuddy/model_check.py`:
  - `CheckResult` (frozen dataclass): `ok`, `text_ok`, `tools_ok`, `latency_ms`, `reason`, with `to_json()` giving exactly `{"ok", "text_ok", "tools_ok", "latency_ms", "reason"}`.
  - `async def check_model(model, timeout_s) -> CheckResult`. Async, so each probe runs under `asyncio.wait_for` and UX 07 can await it inside the API. It takes any `BaseChatModel`, so tests pass `ScriptedChatModel` from `tests/conftest.py`. Tests go in a new `tests/test_model_check.py` (seam 7, models).
- Probe 1, text: the message "Reply with the single word ok." A non-empty reply passes.
- Probe 2, tool call: the model is bound to one tool `ping` (no arguments, returns "pong") and asked to call it. A tool call named `ping` passes; a reply without one fails with `no_tool_call`. The tool itself is never run.
- When probe 1 fails, probe 2 is not run (`tools_ok` false), so a broken model costs one call.
- Each probe has `timeout_s` seconds; over it, the reason is `timeout`. `latency_ms` is the time of both probes together, from an injected clock (default `time.monotonic`).
- One reason per result, from: `ok`, `no_key`, `unauthorized`, `no_credit`, `unknown_model`, `rate_limited`, `timeout`, `no_text`, `no_tool_call`, `error`.
  - An exception with a `status_code` attribute (the OpenAI client's errors carry one) maps 401 to `unauthorized`, 402 to `no_credit`, 404 to `unknown_model`, 429 to `rate_limited`. Any other exception is `error`. An empty text reply is `no_text`.
  - The exception's message is never printed or returned: it may echo the key.
- Command `uv run python -m shopperbuddy.model_check`, through `main(argv=None, settings=None, model=None) -> int` so tests can inject:
  - With no `OPENROUTER_API_KEY` (unset or empty): makes no call, prints `FAIL: no_key` and exits 1.
  - Else builds the model as `make_chat_model` does and prints, one line each: `model: <model name>`, `text: PASS` or `text: FAIL: <reason>`, `tool call: PASS` or `tool call: FAIL: <reason>` (or `tool call: skipped`), then `PASS` or `FAIL: <reason>`. Exit 0 on pass, 1 on fail.
  - It never prints the key or any part of it.
- Config: `[model] check_timeout_s`, default 15, read into a new `Settings.model_check_timeout_s: float = 15.0`. The default keeps the hand-built `Settings` in `tests/conftest.py` and `tests/test_api.py` working.
- The check is never part of the default test suite against a real model; every test here uses a fake.
- `README.md`: a short section "Check the model" with the command and what each reason means.
- `GLOSSARY.md`: add **Model check** (spec, Proposed Glossary Terms).

## Existing tests this changes

None. `Settings` gains a field with a default, so `tests/test_config.py`, `tests/conftest.py` and `tests/test_api.py` stay as they are.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: `ScriptedChatModel(script=["ok", tool_call("ping", {})])` gives `{"ok": true, "text_ok": true, "tools_ok": true, "reason": "ok"}` and an integer `latency_ms`.
- [ ] Unit: `ScriptedChatModel(script=["ok", "I cannot call tools"])` gives `ok` false, `text_ok` true, `tools_ok` false, `reason` "no_tool_call".
- [ ] Unit: a script whose second reply calls a tool named `deal_search` instead of `ping` gives "no_tool_call".
- [ ] Unit: a fake model raising an exception with `status_code` 401, 402, 404 and 429 gives "unauthorized", "no_credit", "unknown_model" and "rate_limited"; a plain `RuntimeError` gives "error"; in each case `tools_ok` is false and the second probe is not called (the script cursor stays at 0 or 1).
- [ ] Unit: a fake model that waits longer than `timeout_s=0.05` gives "timeout".
- [ ] Unit: a script with an empty first reply gives `text_ok` false and "no_text".
- [ ] Unit: `main` with settings that hold no key prints exactly `FAIL: no_key` and returns 1, and the fake model passed in is not called.
- [ ] Unit: `main` with a passing fake model prints the lines `text: PASS`, `tool call: PASS` and `PASS`, and returns 0; with a fake that fails the tool probe it prints `tool call: FAIL: no_tool_call` and returns 1.
- [ ] Unit: `main` with key "KEY-SENTINEL-4242" in the settings and a fake model raising an error whose message contains that key: the captured output holds no "SENTINEL" and no "4242".
- [ ] Unit: `load_settings` on a file without `check_timeout_s` gives 15.0; with `check_timeout_s = 5` gives 5.0.
- [ ] Command: `OPENROUTER_API_KEY= uv run python -m shopperbuddy.model_check` exits 1 and prints `FAIL: no_key` (no network, no cost). The empty variable matters: `load_settings` reads `.env`, which may hold a real key.

## Look at by eye (evidence, not acceptance)

- With a real key, the developer runs the command once and reads that each line is short and plain. Not a test: it costs two model calls.

## Size

About 220 changed lines.
