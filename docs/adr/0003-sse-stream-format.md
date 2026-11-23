# Chat replies stream as Server-Sent Events

Status: Accepted (owner, 2026-11-22)

The API streams each reply as Server-Sent Events on `POST /conversations/{id}/messages`: `token` events carry text chunks, then one `done` event (or one `error` event) ends the stream. We chose SSE over WebSockets because a reply is one-way and SSE is plain HTTP that curl, Streamlit, browsers and mobile clients all read without extra libraries; and over a LangGraph server because the course review needs an API shape we own and can explain. The cost is no server-to-client push outside a request, which no planned feature needs.

Update (flow screens): a `result` event carries one card (a deal, question or compare card, as JSON) each time a tool returns one. A turn sends its `result` events first, then the `token` events, then `done`. `GET /conversations/{id}` items are `{role, text, card}`; a card is its own assistant item with `text` "" and the card JSON, and `card` is null on plain text items.

Update (mascot): a `status` event with `{"phase": "searching"}` is sent once per request, the first time the assistant asks for a tool, before that turn's first `result`; clients that do not know it skip it. A tool that finds nothing streams a `result` with type `"none"` (`{"type": "none", "message": ...}`); history never lists it, so cards in history stay aligned with the stream. Accepted with the ADR.

Update (UX 11, ask about a product): the request body of `POST /conversations/{id}/messages` gains an optional `about` (`{"kind": "product", "id": "<product id>"}`). It counts on a conversation's first message only; the server loads the product by id (an unknown id or any other kind answers 422) and keeps `{kind, id, name}` in the conversation index. `GET /conversations/{id}` gains `about` (that object or null). No existing field changes shape. The stream itself is unchanged.

Update (UX 21, ask about an outside offer): `about.kind` may also be `"trend"` with a trend card `id` (e.g. `live:<source>:<hash>`). The server loads the card from the kept sets; an unknown or ended id answers 422. The conversation index keeps `{kind: "trend", id, name}` with the card title as `name`. A new tool `get_trend(id)` returns a new result card type `offer` (`id`, `title`, `amount`, `amount_label`, `currency`, `shop`, `found_on`, `ends_on`, `reasons`, `source`, `sample`), or a `none` result when the id is unknown or ended; it is a history card like `deal`. The model is told the id only, never the offer text or numbers. Existing card types and `about.kind` `product` are unchanged.
