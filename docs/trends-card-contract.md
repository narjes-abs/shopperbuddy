# Trend card contract (`GET /trends`, `GET /trends/{id}`)

What one card in `cards` carries, for the "Worth a look" tab. Money values are strings with two decimals (`"47.65"`) in `currency`; nothing is computed in the client.

| Field | Type | Meaning |
|---|---|---|
| `amount` | string | Deal price now (or total cost when `amount_label` is `total_cost`). |
| `reference_amount` | string or null | Old price ("statt", UVP, list price, next shop). Null when the source names none. |
| `reference_kind` | string or null | `was_price` (deal post's old price), `list_price`, `next_shop`. |
| `saving_amount` | string or null | `reference_amount - amount`, rounded down. Null without a reference. |
| `saving_share` | string or null | Saving as a share of the reference, `"0.47"` = 47 %. Null without a reference. |
| `shop` | string | Merchant (for mydealz: the shop the deal is at, not "mydealz"). |
| `posted_at` | ISO datetime or null | When the source posted the deal (feed `pubDate`). Null for sample cards. |
| `link` | string or null | Deal page to open. Null for sample cards. |
| `found_on`, `source.fetched_at` | date / datetime | When our refresh read it (fetch time, not post time). |
| `reasons` | list | A `saving` reason only when there is a reference. Hot deals without an old price have none. |
| `sample` | bool | True for sample-catalog cards. |

Render rule: with `reference_amount`, show "~~reference_amount~~ → amount" (and the saving); without it, show `amount` only. Use `posted_at` for "posted 2 h ago"; fall back to `source.fetched_at`.
