# 07: Model allow-list and switch

**What to build:** The config file lists the models the developer allows. The API reports the active model and switches to another one from the list without a restart, but only after the model check of UX 06 passes. The shopper never sees this unless the developer panel is turned on.

**Blocked by:** 06

**Status:** ready-for-agent

**Door:** API change (new endpoints `GET /models` and `PUT /models/active`; `GET /health` gains `model_id`): a one-way-door class in `.claude/rules/flow-project.md`, stop for the owner's yes. All additions; no existing field changes shape, no table. Blast radius: this branch; the Streamlit client is the only client and ignores the new field; `PUT /models/active` answers 403 unless `[developer] panel = true`, which the shipped config leaves off; `GET /models` only reads. Undo: remove the two endpoints and the field.

**Spec:** stories 44, 45, 46, 47, 50; Model Backend Switch, "Backends", "Switching" and "What the shopper sees"; Data Shapes, "Models"; Config additions; Documents to change (new ADR). **Links:** UX 24 decides where the control shows; UX 25 adds the Claude CLI backend. Together with UX 06 this delivers "the user can pick the model" and "multi-model support" from the course brief.

## Rules

- Config:
  - `[[model.choices]]` with `id`, `label`, `backend` (`demo` or `openrouter`; another value is a config error at start). Read into `Settings.model_choices: tuple[ModelChoice, ...] = ()`.
  - `[developer] panel`, read into `Settings.developer_panel: bool = False`.
  - The shipped `config/shopperbuddy.toml` lists the current model and the Demo model, and sets no panel.
  - Both defaults keep the hand-built `Settings` in `tests/conftest.py` and `tests/test_api.py` working.
- New `src/shopperbuddy/models.py` (model registry; seam 7, tests in a new `tests/test_models.py`, endpoints in `tests/test_api.py`):
  - Holds the allow-list, the active choice and its built model.
  - The start model stays as today: the model named in `[model] name` when a key is set, else the Demo model (`make_chat_model`). Its id is `[model] name` for kind `openrouter` and "demo" for kind `demo`; the same holds for a model passed to `create_app(model=..., model_kind=...)`, as `tests/conftest.py` does. Its label is the matching choice's label, else "Demo model" or the model name. The start model may be missing from the list; `active` still shows it.
  - `switch(id)`: an id not on the list raises a not-found error; else it builds the model through an injected factory, runs `check_model` with `Settings.model_check_timeout_s`, and makes it active only when the check passes. A failed check leaves the current model active.
  - A choice with backend `demo` is made active without the check: the Demo model calls no outside service, and it never calls `ping`, so the UX 06 tool probe would always refuse it. Its check result is `{"ok": true, "text_ok": true, "tools_ok": true, "latency_ms": 0, "reason": "ok"}`.
  - The factory is injectable through `create_app(..., model_factory=...)`, so tests build `ScriptedChatModel` or `DemoChatModel` per id. No test builds a real model.
- Per turn: `POST /conversations/{id}/messages` asks the registry for the active model once, at the start of the turn, and passes it in the run config (`configurable.model`). The assistant node in `src/shopperbuddy/agent.py` binds the tools to the model from the config, else to the model `build_graph` was given. So `build_graph`'s signature stays, and its callers in `tests/test_agent.py`, `tests/test_agent_tools.py` and `tests/test_demo_flow.py` do not change. A switch during a turn does not change that turn: the node runs several times in one turn, so asking the registry inside the node could mix two models in one answer. History lives in the checkpointer, so a conversation carries on across a switch.
- `GET /models`: `{"active": {"id", "label", "backend"}, "choices": [...], "panel": bool}`. Always open; `choices` is empty when the panel is off.
- `PUT /models/active` with `{"id": "…"}` (unknown fields 422):
  - 200 with `{"active": …, "check": <check result>}` when the check passes;
  - 409 with the check result (its `reason`) when it fails;
  - 404 when the id is not on the list.
- `PUT /models/active` answers 403 unless `developer_panel` is true.
- `GET /health` gains `model_id` (the active id). Its `model` and the `done` event's `model` follow the active backend kind, so the "Demo" chip of UX 02 follows a switch.
- The switch lasts until the API restarts; the config file sets the default. Nothing is stored.
- A new ADR, number 0004, in `docs/adr/`: model backends and the switch. Allow-list in the config file, check before switch, kept in memory, not a shopper control (the model does no price math).
- `README.md`: two rows in the API table and two lines on turning the panel on.
- `GLOSSARY.md`: add **Model backend**.

## Existing tests this changes

In `tests/test_api.py`: `test_health_reports_the_model_kind` (it compares the whole body; it now also holds `model_id`). `tests/test_api_client.py::test_health_reports_model_kind` stays green: the client still reads `model`.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API: with the panel off, `GET /models` answers 200 with `panel` false and an empty `choices`, and `PUT /models/active` answers 403.
- [ ] API: with the panel on and choices `fake-a` and `fake-b` (backend `openrouter`, factory returning passing `ScriptedChatModel`s), `GET /models` lists both in config order and `active.id` is the start model's id.
- [ ] API: `PUT /models/active {"id": "fake-b"}` answers 200 with `active.id` "fake-b" and `check.ok` true; `GET /health` then returns `model_id` "fake-b".
- [ ] API: a factory whose model never calls `ping` makes `PUT` answer 409 with `reason` "no_tool_call"; `GET /models` still shows the earlier active id.
- [ ] API: `PUT /models/active {"id": "not-listed"}` answers 404; `{"id": "fake-b", "x": 1}` answers 422.
- [ ] API: a turn after a switch is answered by the new model (its scripted text is in the stream), and `GET /conversations/{id}` still returns the messages from before the switch.
- [ ] API: switching to the `demo` choice makes `GET /health` return `model` "demo" and the next turn's `done` event carry `"model": "demo"`.
- [ ] API: `GET /health` with the default test app returns `{"status": "ok", "model": "demo", "model_id": "demo"}`.
- [ ] Unit: `load_settings` on a file without `[[model.choices]]` or `[developer]` gives an empty tuple and `False`; a choice with backend "other" raises a config error naming it.
- [ ] Unit: the registry's `switch` with a failing check leaves `active()` unchanged.

## Look at by eye (evidence, not acceptance)

- No screen changes. With the panel on and a real key, the developer switches once with `curl` and sees the "Demo" chip leave the conversation header on the next page run.

## Size

About 380 changed lines, the ADR and the config included. Split line if it grows: registry, per-turn model and config | the two endpoints, `/health` and the ADR.
