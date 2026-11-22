# Model backends and the checked switch

Status: Accepted (owner, 2026-11-22; decisions A1-A5, B10)

The config file holds an allow-list of models (`[[model.choices]]`: id, label, backend of `demo` or `openrouter`). `PUT /models/active` builds the chosen model, runs the model check of UX 06 (a text probe, then a `ping` tool-call probe), and makes it active only when the check passes; a failed check answers 409 with its reason and the current model stays. A choice with backend `demo` skips the check: it makes no outside call and never calls `ping`.

The active model is kept in memory, so a switch lasts until the API restarts and the config file sets the default. Nothing is stored. A turn reads the active model once at its start and passes it in the run config, so one answer never mixes two models; the conversation history lives in the checkpointer and does not depend on the model. `PUT /models/active` answers 403 unless `[developer] panel = true`, and `GET /models` lists no choices while the panel is off. The switch is a developer control, not a shopper control: the model does no price math (ADR 0002), so which model answers never changes a total.

We chose an allow-list over free model names so a typo or a model that cannot call tools is caught by the check, and in-memory state over a stored setting so there is no table and no leftover choice after a restart. The cost is that a restart forgets a switch. A third backend, the Claude CLI, is planned (UX 25) and plugs in through the same factory and check.
