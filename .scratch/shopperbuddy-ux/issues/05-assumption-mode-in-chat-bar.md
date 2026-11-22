# 05: Assumption mode at the ask bar

**What to build:** The shopper sets how much the assistant asks right where they type: "Balanced" or "Just pick", each with one line that says what it does. The slider in Settings goes, so there is one control in one place.

**Blocked by:** 02

**Status:** ready-for-agent

**Door:** None. Client only. `PUT /profile` already takes `assumption_level`.

**Spec:** stories 14, 15, 16; Screen Requirements, "Home", "Conversation" and "Settings". **Links:** MVP 09 owns asking, saving and corrections. It adds the third step ("Ask me more") and the line that says what was assumed (story 17). This ticket builds neither.

## Why two steps

Today only one thing depends on the level: `deals.py` asks the discount question at level 3 and below and skips it at 4 and 5. A third step would look different and behave the same. It arrives with MVP 09, when a lower level changes behaviour.

## Rules

- One small control in the ask bar row, on Home and in a conversation: a popover labelled with the current mode ("Balanced ⌄" or "Just pick ⌄", key `assumption-mode`). Inside, two choices with one line each:
  - **Balanced**: "I ask when the answer changes your total."
  - **Just pick**: "I skip questions and use only the discounts you saved."
- Mapping: a stored level of 3 or lower shows Balanced; 4 or 5 shows Just pick. Choosing Balanced stores 3; choosing Just pick stores 5.
- The choice applies from the next answer. It is saved on the profile, so it holds for every conversation.
- Settings loses the slider and its caption; its Save no longer sends `assumption_level`.
- Streamlit's chat input cannot hold other controls, so the control sits just above it.

## Existing tests this changes

In `tests/test_streamlit_dialogs.py`: `test_settings_button_opens_dialog_with_slider_and_benefits` (no slider any more) and `test_save_stores_the_slider_level` (replaced by the tests below).

## Acceptance

Each line is a test or a command.

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] Unit: the mapping function gives Balanced for levels 1, 2 and 3 and Just pick for 4 and 5, and stores 3 and 5.
- [ ] Client (AppTest): with a fresh profile the control shows "Balanced", on Home and in a conversation.
- [ ] Client (AppTest): choosing "Just pick" makes `GET /profile` return `assumption_level` 5; a new conversation "Best price for Sony WH-1000XM5" then shows a deal card and no choice buttons.
- [ ] Client (AppTest): choosing "Balanced" again makes it 3; with `benefits_answered` false, a new conversation with the same question shows the buttons "I have a student discount" and "No discounts". Together with the line above this proves the two steps behave differently.
- [ ] Client (AppTest): both explanation lines are on the page when the popover is open.
- [ ] Client (AppTest): the Settings dialog has no slider, and Save leaves `assumption_level` unchanged.

## Look at by eye (evidence, not acceptance)

- The control and the input at 420 px width, light and dark: the control reads as part of the ask bar and does not cover the last message.

## Size

About 200 changed lines.

## Note for the owner or lead

MVP 09 needs two more acceptance lines, which this folder cannot write: the third step "Ask me more" with a test that proves it behaves differently, and "when a question is skipped, the card says what was assumed and offers a way to change it".
