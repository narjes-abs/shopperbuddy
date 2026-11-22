# 24: Where the model control shows

**What to build:** A client control for the model switch of UX 07. Recommended placement: a "Model (developer)" section in Settings that appears only when the API says the developer panel is on. It shows the active model, the choices from the allow-list, and one button that checks and switches. A failed check says why, and the current model stays.

**Blocked by:** 07

Note: the `intent.md` change below was done in F0 (2026-11-22).

**Status:** ready-for-agent. Open Question 4 was decided on 2026-11-22 (`decisions.md`): a Settings section, shown only when `[developer] panel = true`.

**Door:** none. Client only; `GET /models` and `PUT /models/active` exist from UX 07 and are unchanged.

**Spec:** stories 44, 45, 46; Model Backend Switch, "Switching", "What the shopper sees"; Screen Requirements, "Settings"; Data Shapes, "Models"; Documents to change (`intent.md` section 9, optional tasks); decisions.md, "Where the spec departs", row 1; Open Questions 4. **Links:** UX 05 (the ask bar row, if the owner picks the chat bar).

## Decided 2026-11-22

- The control is a Settings section, shown only when `[developer] panel = true`. It is never in the chat bar.
- The proposed strings below stand.
- `intent.md` section 9 changes "with no in-app developer screen" to "with a developer panel that is off by default".

## Rules

- Files: `clients/streamlit/dialogs.py` (the Settings section), `clients/streamlit/api_client.py` (`models()`, `switch_model(id)`), `intent.md` section 9 (optional tasks: the model control is in Settings behind the developer panel), `README.md` ("Check the model": how to turn the panel on).
- Seams: seam 3 (AppTest against a test API started with `[developer] panel = true`, two choices, and an injected check that passes for one and fails for the other), seam 1 for the client calls.
- Tests: additions to `tests/test_streamlit_dialogs.py` and `tests/test_api_client.py`; a second API fixture with the panel on.
- `GET /models` answers 403 (panel off) or fails: the section is absent. The shopper never sees it.
- The section (proposed strings): heading "Model (developer)"; the line "Active: <label>"; a radio of the choices' labels, the active one selected; a button "Check and switch".
- `PUT /models/active` answers 200: "Switched to <label>." and the active line updates. 409: "Not switched: <reason>." with the reason word of UX 06 (for example `no_tool_call`), and the radio returns to the active model. The call can take up to two probes of 15 seconds each; the button shows a spinner meanwhile.
- No key, URL or backend detail is shown beyond the label.

## Existing tests this changes

None expected. `test_settings_button_opens_dialog_with_slider_and_benefits` (as UX 05 leaves it), `test_save_with_student_discount_then_forget` and `test_save_stores_the_slider_level` (as UX 05 leaves it) run with the panel off and must still see no model section.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Client (AppTest): with the panel off, Settings has no "Model (developer)" and no "Check and switch".
- [ ] Client (AppTest): with the panel on, Settings shows "Model (developer)", "Active: <label of the default>" and one radio option per allow-list entry.
- [ ] Client (AppTest): choosing the passing choice and clicking "Check and switch" shows "Switched to <label>." and `GET /health` then reports its `model_id`.
- [ ] Client (AppTest): choosing the failing choice shows "Not switched: no_tool_call." and `GET /models` still reports the earlier active model.
- [ ] Unit (`ApiClient`): `models()` returns None on 403; `switch_model` returns the check result on 409 without raising.

## Look at by eye (evidence, not acceptance)

- Settings at 420 px width, light and dark, with the panel on and three choices: the section sits below the shopper sections and reads as separate; the failure line wraps cleanly.
- With the panel off, Settings looks exactly as before.

## Size

About 150 changed lines.
