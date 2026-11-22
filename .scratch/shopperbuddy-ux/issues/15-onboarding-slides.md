# 15: Onboarding slides

**What to build:** A first-time shopper sees three short slides that say what the assistant does, with an optional name field and "Get started" always in reach under them. "Get started" saves the name, marks the intro as seen and opens Home. Settings can show the intro again.

**Blocked by:** 14

**Status:** ready-for-agent

**Door:** None. Client only; it uses `display_name` and `onboarding_seen` of UX 14.

**Spec:** stories 37, 38, 39, 40, 42; Screen Requirements, "Onboarding" and "Settings"; Testing Decisions, seam 8. **Links:** unblocks MVP 16 (Buddy's badge on each slide); this screen leaves the slot. Open Question 7 was decided on 2026-11-22: drawn card shapes. MVP 16 then puts Buddy on the badge (slide 1 Found a deal, slide 2 Comparing, slide 3 Asking).

## Rules

- View `onboarding` in `clients/streamlit/views.py`: shown instead of Home when `GET /profile` says `onboarding_seen` false. Any `view` in the URL waits until the intro is seen. When the API is down, the error screen shows, never the slides.
- A carousel of three slides, drawn as HTML with `st.html(..., unsafe_allow_javascript=True)`. Each slide: a picture, a headline with one word in a pill, one line of text, page dots. Exact texts:

| # | Headline (pill word) | Line | Picture |
|---|---|---|---|
| 1 | Know the real **total** | Price, delivery and your own discounts, added up for every shop. | The shape of a deal card, drawn without numbers |
| 2 | Choose without the **stress** | Say what you need. Get a short list that fits, with the best pick marked. | The shape of two product cards, one marked "Best fit" |
| 3 | Tell me **once** | I remember your discounts and ask only when it changes your total. | The discount choices the profile offers, as chips (names from `available_benefits`, escaped) |

- Each slide holds an empty element `sb-mascot-slot` for MVP 16. The screen never draws Buddy itself.
- Behaviour, in `clients/streamlit/onboarding/carousel.js` (pure functions plus a thin DOM part): advance every 5 seconds; a swipe moves both ways (wrapping); touching or focusing pauses; with `prefers-reduced-motion: reduce` nothing moves by itself.
- Under the carousel, fixed and always visible (Streamlit widgets, not in the HTML): a text input "What should I call you? (optional)" (key `onboarding-name`, max 40 characters) and a primary button "Get started" (key `onboarding-start`).
- "Get started" sends one `PUT /profile` with `onboarding_seen` true and, when the field is not empty, `display_name`. Then Home opens.
- Leaves out: a Skip button, any digit or currency sign on a slide, any product photo, any promise of trends or contracts.
- Settings: a button "Show intro again" (key `settings-intro`) sends `onboarding_seen` false and reruns, so the slides show.
- Test fixtures: the `api_url` fixture in `tests/conftest.py` marks the intro as seen, so existing Home tests keep landing on Home; a second fixture `fresh_api_url` gives a fresh profile.
- The JS tests live in `tests/js/carousel.test.js`; `tests/test_mascot_controller.py` already runs every `tests/js/*.test.js` with `node --test` from `uv run pytest -q`.
- `GLOSSARY.md`: add **Onboarding**.

## Existing tests this changes

- `tests/conftest.py`: the `api_url` fixture marks the intro as seen (one `PUT /profile` after start-up), and `fresh_api_url` is added. With that, no test in `tests/test_streamlit_app.py` or `tests/test_streamlit_dialogs.py` changes.
- `tests/test_streamlit_app.py::test_unreachable_api_shows_friendly_error_without_traceback` stays green and also asserts that "Get started" is absent.

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Client (seam 3, AppTest, fresh profile): the page shows "Know the real", "total", "Choose without the", "Tell me", the input "What should I call you? (optional)" and the button "Get started"; there is no button "Skip" and no "What are you shopping for today?".
- [ ] Client (seam 3): typing "Mia" and clicking "Get started" shows "Hi Mia," on Home; `GET /profile` has `onboarding_seen` true and `display_name` "Mia".
- [ ] Client (seam 3): clicking "Get started" with an empty field shows Home with no "Hi"; `display_name` stays null.
- [ ] Client (seam 3): a fresh page after "Get started" opens Home, not the slides.
- [ ] Client (seam 3): on Home, Settings, "Show intro again" shows the slides again.
- [ ] Client (seam 3): with the API down, the page shows the error and no "Get started".
- [ ] Unit (seam 4): the slides' text (headlines and lines) holds no digit, no "€" and no "%"; slide 3 lists "Student discount" from `available_benefits`.
- [ ] JS (seam 8): `nextIndex(2, 3, +1)` is 0 and `nextIndex(0, 3, -1)` is 2.
- [ ] JS (seam 8): with a fake clock, the carousel advances after 5000 ms and not before; paused after a touch or focus; with reduced motion it never advances by itself.
- [ ] JS (seam 8): a swipe of 60 px left moves forward, right moves back, and 10 px moves nothing.

## Look at by eye (evidence, not acceptance)

- The slides at 420 px width, light and dark: "Get started" visible without scrolling on each slide; the pill word readable in both themes.
- Swipe on a phone or a touch emulator; touching stops the motion.
- With reduced motion turned on in the system, nothing moves.

## Size

About 380 changed lines, the fixture change included. Split line if it grows: the slides, name field, Get started and "Show intro again" (no motion) | the timer and swipe in `carousel.js` with its tests.
