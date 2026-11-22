# 11: Ask about a product

**What to build:** From a product page the shopper asks a question without typing the product's name: a suggested question or the ask bar "Ask about <name>". The first message carries `about`; the server loads the product by id, so the client never sends the product's facts. The conversation shows "About: <name>" and links back to the page.

**Blocked by:** 01, 10

**Status:** ready-for-agent

**Door:** API change: `POST /conversations/{id}/messages` gains an optional `about`; `GET /conversations/{id}` gains `about`; `GET /products/{id}` fills `prompts`. A one-way-door class in `.claude/rules/flow-project.md`: stop for the owner's yes. Added fields only; no existing field changes shape, and the `about` column already exists in the UX 01 table, so no schema change. Blast radius: this branch; the Streamlit client is the only API client. Undo: drop the field from the request model and the response, leave the column null.

**Spec:** stories 5, 23, 24; Screen Requirements, "Product page" (section 7) and "Conversation" (section 2); Data Shapes, "Starting a conversation about something", "History list" and "Product page" (`prompts`); caching table, "Item in a conversation"; Content Rules 8 and 9. **Links:** with UX 10, unblocks MVP 18. ADR 0003 (accepted on 2026-11-22, see `decisions.md`) gains `about`. UX 21 adds kind `trend`.

## Rules

- Request: `MessageIn` gains `about: {"kind": "product", "id": str} | None`. Kind `trend` answers 422 until UX 21. An unknown product id answers 422.
- `about` counts on a conversation's first message only. On a later message it is ignored; the conversation keeps the item it started with.
- The server loads the product from the catalog by id and writes `{"kind": "product", "id", "name"}` into the conversation index row (UX 01's `about` column).
- How the item reaches the model: each turn of a conversation with `about` gets one extra system line after the system prompt, "The shopper is asking about the catalog product <name>." It holds the name only: no price, shop, date or digit from the catalog other than those in the name itself. Prices still come from the tools.
- The Demo model (`chat_models.py`, `demo_step`) gains two rules:
  1. A message holding "alternative" and a known product calls `discover` with `need` set to that product's category name. This rule runs before the existing named-product rule.
  2. A message that names no product and no category, in a conversation with `about`, calls `deal_search` for that product. This rule runs after the open-question rule and before the demo text.
- `GET /conversations/{id}` gains `about` (`{"kind", "id", "name"}` or null), read from the index. `GET /conversations` already carries it (UX 01).
- `GET /products/{id}` fills `prompts`, built per request from the catalog and the profile:
  - `my_discounts`: label "Do my discounts apply?", text "Best price for <name> with my discounts". Only while `benefits_answered` is false and a shop benefit applies at a shop that sells the product.
  - `alternatives`: label "Cheaper alternatives?", text "Cheaper alternatives to <name>". Only when the product's category holds at least two other products.
- Client, product page section 7 (`clients/streamlit/product_page.py`): one button per prompt (key `prompt-<id>`, showing its label), then `st.chat_input("Ask about <name>")`. A tap or a typed message creates the conversation id, sends with `about = {"kind": "product", "id": <p>}` and opens `view=chat&c=<id>`.
- `ApiClient.send(conversation_id, text, about=None)` passes `about` through; nothing else about the item is sent.
- Conversation, section 2: when `about` is set, a line "About: <name>" under the header, as a button (key `about-link`) that opens `view=product&p=<id>&from=chat&c=<id>`.
- The product name is escaped wherever it goes into markup.
- `docs/adr/0003-sse-stream-format.md`: add `about` on a message and in the history. `README.md`: the API table rows. `GLOSSARY.md`: nothing new.

## Existing tests this changes

None expected. `about` is optional, and no existing test message holds "alternative", so `tests/test_chat_models.py` (rules 1 to 5) stays green.

## Acceptance

Each line is a test or a command. Numbers from spec.md, "Facts for acceptance lines".

- [ ] `uv run pytest -q` and `uv run mypy` pass.
- [ ] API (seam 1): with `benefits_answered` true, `POST /conversations/c1/messages` with text "Is it a good price?" and `about {"kind": "product", "id": "sony-wh1000xm5"}` streams a `result` of type deal whose best is AudioHub 268.99.
- [ ] API (seam 1): `GET /conversations/c1` and `GET /conversations` both carry `about` `{"kind": "product", "id": "sony-wh1000xm5", "name": "Sony WH-1000XM5"}`; the list item's `title` is "Is it a good price?".
- [ ] API (seam 1): `about` with id "no-such-product" answers 422; kind "trend" answers 422.
- [ ] API (seam 1): a second message on c1 with `about` naming "bose-qc-ultra" leaves `about` on Sony.
- [ ] API (seam 7): a recording fake model sees the line "The shopper is asking about the catalog product Sony WH-1000XM5." and no message it receives holds "268.99", "279.00" or "AudioHub" before the first tool call.
- [ ] Unit (seam 7): Demo model, "Cheaper alternatives to Sony WH-1000XM5" calls `discover` with `need` "headphones"; "Is it comfy?" with `about` Sony calls `deal_search` for Sony; "Is it comfy?" without `about` keeps rule 5 (the demo text).
- [ ] API (seam 1): `GET /products/sony-wh1000xm5` on a fresh profile returns `prompts` with ids `my_discounts` and `alternatives`, texts "Best price for Sony WH-1000XM5 with my discounts" and "Cheaper alternatives to Sony WH-1000XM5".
- [ ] API (seam 1): with `benefits_answered` true, `my_discounts` is absent; for a product whose shops have no shop benefit, `my_discounts` is absent.
- [ ] API (seam 1): each prompt text, sent with its `about` to the Demo model, produces a `result` of type deal, question or compare. No suggested question leads to a dead end.
- [ ] Client (seam 3, AppTest): on `?view=product&p=sony-wh1000xm5`, clicking "Cheaper alternatives?" sets `view` to "chat" and a new `c`, shows "About: Sony WH-1000XM5" and product tiles.
- [ ] Client (seam 3): typing "Is it a good price?" into the input "Ask about Sony WH-1000XM5" opens a conversation with a deal card for AudioHub.
- [ ] Client (seam 3): clicking "About: Sony WH-1000XM5" opens `view=product&p=sony-wh1000xm5`.
- [ ] Client (seam 3): a conversation started from Home has no "About:" line.

## Look at by eye (evidence, not acceptance)

- The product page bottom at 420 px width, light and dark: prompt buttons above the input, input pinned.
- The "About:" line under the conversation header on one line with a long product name.

## Size

About 370 changed lines. Split line if it grows: the API part (`about`, the Demo rules, `prompts`) | the client part (section 7 and the "About:" line).
