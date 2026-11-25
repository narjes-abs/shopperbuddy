"""The events of the progress stream (`?progress=true` on the chat routes); see docs/progress-stream.md.

Same SSE framing as the plain stream (`event: <name>` then `data: <json>`). A turn sends `status`,
`partial_result` and `token` events as work finishes, then `budget_hit` when a limit stopped it,
then exactly one `final` (or one `error` when the turn failed).
"""

from __future__ import annotations

import json
from typing import Any, ClassVar, Literal

from pydantic import BaseModel

from shopperbuddy.agent import TurnOutcome
from shopperbuddy.budget import Limit

StopReason = Limit | Literal["steps"]

TOOL_LABELS = {
    "get_product": "Finding the product",
    "get_cached_deal": "Checking saved deals",
    "get_offers": "Checking shop prices",
    "get_deals": "Checking coupons",
    "get_shop_benefits": "Checking shop benefits",
    "compute_total_cost": "Working out the total",
    "deal_search": "Finding the best deal",
    "search_products": "Comparing products",
    "get_trend": "Reading the offer",
    "get_price_history": "Checking earlier prices",
    "update_setting": "Updating your settings",
}
DEFAULT_LABEL = "Working"


class StreamEvent(BaseModel):
    event: ClassVar[str]

    def sse(self) -> str:
        return f"event: {self.event}\ndata: {json.dumps(self.model_dump(mode='json'))}\n\n"


class StatusEvent(StreamEvent):
    """Progress of one round of tool calls: `done` of `total` finished; `label` names the step."""

    event: ClassVar[str] = "status"
    label: str
    done: int
    total: int


class PartialResultEvent(StreamEvent):
    """A card ready before the turn ends, made by code (prices from the pricing module)."""

    event: ClassVar[str] = "partial_result"
    card: dict[str, Any]


class SettingEvent(StreamEvent):
    """What a settings change or suggestion says. `id` is the change id (undo it at
    `POST /settings/changes/{id}/undo`) or the suggestion id (`/settings/suggestions/{id}/accept`)."""

    id: int
    key: str
    op: str
    value: Any
    reason: str
    label: str


class SettingChangedEvent(SettingEvent):
    """The agent applied a change the shopper stated in their message."""

    event: ClassVar[str] = "setting_changed"


class SettingSuggestedEvent(SettingEvent):
    """The agent stored a suggestion; nothing changed until the shopper accepts it."""

    event: ClassVar[str] = "setting_suggested"


SETTING_EVENTS: dict[str, type[SettingEvent]] = {
    "setting_changed": SettingChangedEvent,
    "setting_suggested": SettingSuggestedEvent,
}


class TokenEvent(StreamEvent):
    event: ClassVar[str] = "token"
    text: str


class BudgetHitEvent(StreamEvent):
    """A limit stopped the turn early. Not an error: `final` follows with what was found."""

    event: ClassVar[str] = "budget_hit"
    limit: StopReason
    message: str


class FinalEvent(StreamEvent):
    """The last event of a turn that did not fail. `cards` are the turn's cards in order (the
    plain stream's `result` events); `card` is the last of them; `text` is the reply."""

    event: ClassVar[str] = "final"
    conversation_id: str
    model: str
    text: str
    cards: list[dict[str, Any]]
    card: dict[str, Any] | None
    more_available: bool
    outcome: TurnOutcome  # found | none | question | clarify | failed (see docs/progress-stream.md)
    advice: bool = False  # the text is general advice no tool backs: label it, it holds no prices


class ErrorEvent(StreamEvent):
    event: ClassVar[str] = "error"
    message: str


def label_of(tool_names: list[str]) -> str:
    """One label for a round of tool calls: the tool's own label, or a count when they differ."""
    if len(set(tool_names)) == 1:
        return TOOL_LABELS.get(tool_names[0], DEFAULT_LABEL)
    return f"Checking {len(tool_names)} things" if tool_names else DEFAULT_LABEL
