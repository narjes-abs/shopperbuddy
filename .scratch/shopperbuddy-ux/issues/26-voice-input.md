# 26: Voice input

**What to build:** A microphone inside the ask bar. The shopper speaks, the API turns the audio into text, and the text goes on as if typed. The client still talks only to the API. Voice is off until the owner picks a speech-to-text service.

**Blocked by:** 02

**Status:** needs-info. Parked on 2026-11-22: not in this submission (`decisions.md`). If the owner reopens this, the answers below are still needed.

**Door:** API change (new endpoint `POST /transcribe`; `/health` gains `voice`). One-way-door class in `.claude/rules/flow-project.md`: stop for the owner's yes. If the chosen service is remote, it is also outside requests carrying the shopper's voice: a separate yes. Blast radius: this branch; the only API client is the Streamlit client; with voice off nothing changes. Undo: remove the endpoint and set `accept_audio` back to false.

**Spec:** story 52; API additions; Further Notes, "Streamlit 1.67" (`st.chat_input(accept_audio=True)`); Open Questions 6; decisions.md, item 7. **Links:** MVP 10 (a transcript is shopper text like any message).

## Needs from the owner

1. Open Question 6: a local speech model (no key, audio stays on the machine, bigger install), an OpenAI-compatible transcription endpoint (a key, audio leaves the machine), or another service.
2. Whether the transcript is sent at once or shown first so the shopper can fix it. Streamlit's chat input cannot be filled in from code, so "shown first" needs a small confirm step ("Send" / "Discard") under the input. Proposed: sent at once and shown as the shopper's message.
3. The limits: proposed 60 seconds and 5 MB per recording.

## Rules

- Files: `src/shopperbuddy/api.py` (`POST /transcribe`, `voice` on `/health`), new `src/shopperbuddy/transcribe.py` (a `Transcriber` protocol and the chosen service), `src/shopperbuddy/config.py` (`[voice] backend` default "off", `max_bytes`, `max_seconds`), `config/shopperbuddy.toml`, `.env.example` (key name only, if a paid service), `clients/streamlit/app.py` (the ask bar), `clients/streamlit/api_client.py` (`transcribe(audio)`), `README.md` (API table row, how to turn voice on).
- Seams: seam 1 (`TestClient` with a fake `Transcriber` that returns fixed text), seam 3 (AppTest, mic present or absent). No test calls a real service.
- Tests: new `tests/test_transcribe.py`; additions to `tests/test_streamlit_app.py`.
- `POST /transcribe`: multipart field `audio`, WAV as recorded by the browser. Answer `{"text": "…"}` (shape proposed, not in spec). Over the size limit: 413. Not audio: 415. Voice off: 503. A service error: 502 with a fixed message, never the service's own text.
- `/health` gains `"voice": bool`. The client sets `accept_audio` from it, so with voice off there is no mic.
- A transcript longer than 4000 characters (the input limit) is cut to 4000.
- Audio is never stored and never logged; the transcript is not logged either, like a typed message.
- With the recommended answer to need 2: the transcript is sent on the same path as typed text, with the assumption mode of UX 05.

## Existing tests this changes

- `tests/test_streamlit_app.py`: `test_chat_input_shows_message_and_streamed_reply` (the input's value may now carry audio; text input behaves as before) and `test_chat_input_stops_at_the_api_text_limit` (stays `max_chars == 4000`).
- `tests/test_api.py`: `test_health_reports_the_model_kind` (the answer gains `voice`).

## Acceptance once answered

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API: with voice off, `POST /transcribe` answers 503 and `/health` reports `"voice": false`.
- [ ] API: with a fake transcriber returning "best price for sony headphones", posting a small WAV answers 200 with `{"text": "best price for sony headphones"}`.
- [ ] API: a body over `max_bytes` answers 413; a text file answers 415.
- [ ] API: a transcriber that raises answers 502, and the response holds none of the error's text.
- [ ] API: the captured log output of a transcribe call holds neither the transcript nor any audio bytes.
- [ ] API: a 5000-character transcript comes back as 4000 characters.
- [ ] Client (AppTest): with voice off, the chat input does not accept audio; with voice on, it does.
- [ ] Client (AppTest): with voice on and a fake transcript, submitting audio shows the transcript as the shopper's message and a streamed reply follows.

## Look at by eye (evidence, not acceptance)

- The ask bar at 420 px width, light and dark, with and without the mic: the assumption mode row and the input still line up; recording and sending work on a phone browser.

## Size

About 220 changed lines.
