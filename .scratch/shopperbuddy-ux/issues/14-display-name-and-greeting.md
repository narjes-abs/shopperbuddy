# 14: Display name and greeting

**What to build:** The shopper may give a name once. Home greets them with it ("Hi <name>,") and the avatar shows its first letter. The name is kept in the local app file, changed in Settings, and never sent to the model or written to a log. The profile also learns whether the intro was seen (used by UX 15).

**Blocked by:** 04

**Status:** ready-for-agent

**Door:** API change: `GET /profile` and `PUT /profile` gain `display_name` and `onboarding_seen`. A one-way-door class in `.claude/rules/flow-project.md`: stop for the owner's yes. Added fields only; the `profile(key, value)` table gets two new keys, no new column, so no schema change. Blast radius: this branch; the Streamlit client is the only API client; `data/` is local and git-ignored. Undo: drop the two fields; the stored keys are ignored.

**Spec:** stories 40, 41; Data Shapes, "Shopper profile"; Screen Requirements, "Home" (sections 1 and 2) and "Settings". **Links:** MVP 10 covers the name in logs. Open Question 10 was decided on 2026-11-22: yes, in the local app file only.

## Rules

- `Profile` gains `display_name: str | None = None` and `onboarding_seen: bool = False`. `ProfileStore.load` and `save` list both keys (they list keys by hand today).
- `ProfileIn` gains `display_name: str | None` and `onboarding_seen: bool | None` (strict bool).
- `display_name` is trimmed. After trimming: 1 to 40 characters and no control characters, else 422. An empty string (or only spaces) clears it to null. `null` in a request means "unchanged", as for every other field (`put_profile` drops `None` fields).
- `ProfileOut` gains both fields.
- The name is never part of any message to the model, never in a tool result, and never in a log line, including `logger.exception`. It is not sent anywhere but the client.
- Home header: the avatar button (UX 04, key `home-settings`) shows the name's first letter, upper-cased, or a plain person mark "👤" when there is no name.
- Home headline: "Hi <name>," on its own line above "What are you shopping for today?" when a name is set; without a name, only the second line. The name is HTML-escaped.
- Settings: a text input "Your name" (key `settings-name`, max 40 characters) filled with the current name; Save sends `display_name` (an empty field clears it).
- `GLOSSARY.md`: add **Display name**. `README.md`: the profile row of the API table.

## Existing tests this changes

- `tests/test_flow_api.py::test_get_profile_shape` stays green (it checks fields, not the full key set); add the two new fields to it.
- `tests/test_profile.py::test_missing_file_loads_defaults` stays green; extend it with the two defaults.
- `tests/test_streamlit_dialogs.py::test_save_with_student_discount_then_forget`: Save now also sends `display_name`; the test stays green if the field is left empty, which keeps the name null.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API (seam 1): a fresh `GET /profile` has `display_name` null and `onboarding_seen` false.
- [ ] API (seam 1): `PUT /profile` with `display_name` "  Mia  " stores "Mia"; a new app on the same files returns "Mia".
- [ ] API (seam 1): `display_name` "" clears it to null; a request without `display_name` leaves it as it was.
- [ ] API (seam 1): a name of 41 characters, and one holding "\n", answer 422.
- [ ] API (seam 1): `onboarding_seen` true is stored; `onboarding_seen` "yes" answers 422.
- [ ] API (seam 7): with `display_name` "Mia", one turn "Best price for Sony WH-1000XM5" through a recording fake model: no message the model receives holds "Mia", and the captured log output (including a turn whose model raises) holds no "Mia".
- [ ] Client (seam 3, AppTest): with `display_name` "Mia", Home shows "Hi Mia," and "What are you shopping for today?", and the avatar button's label is "M".
- [ ] Client (seam 3): with no name, Home has no "Hi" and the avatar label is "👤".
- [ ] Client (seam 3): in Settings, typing "Sam" into "Your name" and Save gives `GET /profile` `display_name` "Sam" and Home "Hi Sam,".
- [ ] Unit (seam 4): the headline helper escapes a name "<b>x</b>".

## Look at by eye (evidence, not acceptance)

- Home at 420 px width, light and dark, with no name, "Mia" and a 40-character name: the greeting wraps cleanly and Buddy stays centred.
- The avatar letter centred in its circle.

## Size

About 210 changed lines.
