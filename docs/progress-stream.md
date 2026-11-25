# Progress stream contract

`POST /conversations/{id}/messages?progress=true` and `POST /conversations/{id}/answer?progress=true` take the same body as without the flag. They answer with the same SSE framing as the plain stream (ADR 0003), one `event: <name>` line and one `data: <json>` line per event, so `parse_sse` in `clients/streamlit/api_client.py` reads it unchanged. Without `?progress=true` the routes answer exactly as before. The typed models are in `src/shopperbuddy/stream_events.py`.

## Events

| Event | Data | When |
|---|---|---|
| `status` | `{label, done, total}` | A round of tool calls starts (`done` 0) and each time one call finishes. `label` is short shopper text such as "Checking shop prices". A Deal search also sends one per stage, with labels such as "Found prices at 4 shops", "Checking benefits for AudioHub…" and "Working out the totals"; `done` and `total` then repeat the round's numbers. |
| `partial_result` | `{card}` | A tool returned a card (`deal`, `compare`, `offer` or `question`) before the reply is written. Every number in a card comes from the pricing module, never from the model. |
| `setting_changed` | `{id, key, op, value, reason, label}` | The agent applied a Settings change the shopper stated in their message (`update_setting`). `id` is the change id: `POST /settings/changes/{id}/undo` puts the old value back. |
| `setting_suggested` | `{id, key, op, value, reason, label}` | The agent stored a Settings change as a suggestion; nothing changed yet. `id` is the suggestion id: `POST /settings/suggestions/{id}/accept` applies it, `.../dismiss` drops it, `GET /settings/suggestions` lists the pending ones. |
| `token` | `{text}` | A chunk of the reply text. |
| `budget_hit` | `{limit, message}` | A limit stopped the turn early. `limit` is `tool_calls`, `fetches`, `timeout` or `steps`. This is not an error: `final` follows. |
| `final` | `{conversation_id, model, text, cards, card, more_available, outcome, advice}` | Last event of every turn that did not fail. `cards` lists the turn's cards in order, the same cards the plain stream sends as `result` events (including a `none` card; setting events are not cards and are not in `cards`). `card` is the last of them that is not `none`, or null. `text` is the whole reply. `more_available` is true after a `budget_hit`. `advice` is true when the text holds general advice (see below). |
| `error` | `{message}` | The turn failed. It is the last event, and no `final` is sent. |

## Turn outcome

`outcome` tells the client how the turn went, so the mascot is chosen from state and never from reply text. It is sent on `final` here, on the plain stream's `done` event (`{conversation_id, model, outcome, advice}`), and as `outcome` on `GET /conversations/{id}` (the last turn, or null before the first one).

| Outcome | Meaning |
|---|---|
| `found` | The turn found a `deal`, `compare` or `offer` card, or it was a follow-up that searched nothing new about a result already found. |
| `none` | The search ran and found nothing, or the shopper skipped the open question. |
| `question` | The turn waits on a quick question. |
| `clarify` | No search ran: the request was not clear yet, or the shopper only told something about themselves (a setting or memory may have been saved). The assistant answered or asked what the shopper needs. |
| `failed` | The turn failed (an `error` event on the stream). |
| `interrupted` | History only. The server stopped during that turn. The history then ends with an assistant item "This answer was interrupted. Please ask again.", and the next message resumes the lost request. |

## Order

1. `status`, `partial_result` and `token` events interleave as work finishes. A `partial_result` always comes before the `token` events of the reply that follows it.
2. `budget_hit`, at most once.
3. Exactly one `final`, or one `error`.

A turn that stops on the quick question sends the `question` card as a `partial_result`, and that card is `final.card`. A clarify turn, which asks the shopper what they mean, sends only `token` events and then a `final` with `card` null.

## General advice

When a search finds nothing (a `none` card or a failed step, outcome `none`), or the shopper asks a general shopping question (router goal `advice`; outcome `clarify`, or during a search that search's own outcome, which the search keeps), the model answers in free text with general advice. That text arrives as one `token` (it is checked before it is sent: every sentence with a currency amount is dropped), never with a card, and `advice` is true on `final` and `done`. In `GET /conversations/{id}` the message carries `advice: true`. The client shows "General advice, not checked prices" under it. A turn that hit its budget gets no advice: its fixed line offers to continue.

## Budget

A turn's limits come from `[budget]` in `config/shopperbuddy.toml`. These are the defaults:

| Key | Default | What it limits |
|---|---|---|
| `max_tool_calls` | 12 | Tool calls in one turn. A deal turn uses 7. |
| `max_fetches` | 6 | Outside fetches in one turn. A tool that fetches charges `TurnSpend.take_fetch()`. |
| `max_candidates` | 10 | List items per tool result that the model reads. The card keeps every item. |
| `max_tool_tokens` | 1500 | About this many tokens (4 characters each) per tool result that the model reads. |
| `turn_timeout_s` | 90 | Seconds one turn may run. |
| `top_shops` | 3 | A Deal search looks up benefits (cashback, points, bank offers) only for this many shops, cheapest price first. |

When a limit is hit, the turn ends in code with "I stopped here to keep this quick. Ask me to continue for more." No further model call is made, and the thread stays valid for the next message.
