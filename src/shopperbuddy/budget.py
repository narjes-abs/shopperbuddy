"""The per-turn budget: how much one chat turn may spend before it stops with what it has.

`TurnBudget` is the `[budget]` config block. `TurnSpend` is one HTTP turn's counter; the API makes
a fresh one per turn and passes it in `configurable["spend"]`. The agent's tools node is the only
place that charges tool calls; a tool that fetches from outside charges `take_fetch()` itself.
A hit is never an error: the turn ends with the best result so far and says more is available.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

Limit = Literal["tool_calls", "fetches", "timeout"]

BUDGET_HIT_TYPE = "budget_hit"
WRAP_UP_TEXT = "I stopped here to keep this quick. Ask me to continue for more."
CHARS_PER_TOKEN = 4  # shortcut: a rough token count, no tokenizer per provider


@dataclass(frozen=True)
class TurnBudget:
    max_tool_calls: int = 12
    max_fetches: int = 6
    max_candidates: int = 10
    max_tool_tokens: int = 1500
    turn_timeout_s: float = 90.0
    top_shops: int = 3  # shops the Deal search checks benefits for, cheapest price first


class TurnSpend:
    """What one turn has used so far. Single event loop, so no lock is needed."""

    def __init__(self, budget: TurnBudget) -> None:
        self.budget = budget
        self.tool_calls = 0
        self.fetches = 0
        self.hit: Limit | None = None

    def take_tool_call(self) -> bool:
        if self.tool_calls >= self.budget.max_tool_calls:
            self.hit = self.hit or "tool_calls"
            return False
        self.tool_calls += 1
        return True

    def take_fetch(self) -> bool:
        if self.fetches >= self.budget.max_fetches:
            self.hit = self.hit or "fetches"
            return False
        self.fetches += 1
        return True


def budget_hit_note(limit: Limit) -> str:
    return json.dumps({"type": BUDGET_HIT_TYPE, "limit": limit, "message": "Budget reached for this turn."})


def _candidates(value: Any) -> bool:
    """A list of records (products, offers): the lists the budget cuts. A list of plain values,
    such as a compare card's metric names, is what the result means and is never cut."""
    return isinstance(value, list) and any(isinstance(v, dict) for v in value)


def _cut_lists(value: Any, max_items: int) -> Any:
    """Record lists longer than `max_items` keep their first items; their object gains
    `more_available`."""
    if isinstance(value, list):
        kept = value[:max_items] if _candidates(value) else value
        return [_cut_lists(v, max_items) for v in kept]
    if isinstance(value, dict):
        out = {k: _cut_lists(v, max_items) for k, v in value.items()}
        if any(_candidates(v) and len(v) > max_items for v in value.values()):
            out["more_available"] = True
        return out
    return value


def trim_for_model(content: str, budget: TurnBudget) -> str:
    """The model's view of one tool result: at most `max_candidates` items per list, then fewer
    until it fits `max_tool_tokens`. Stays valid JSON; text that is not JSON is cut at the limit.
    The stored result (the card the app draws) is never changed."""
    limit = budget.max_tool_tokens * CHARS_PER_TOKEN
    try:
        data = json.loads(content)
    except ValueError:
        return content if len(content) <= limit else content[:limit]
    items = budget.max_candidates
    trimmed = json.dumps(_cut_lists(data, items))
    while len(trimmed) > limit and items > 1:
        items //= 2
        trimmed = json.dumps(_cut_lists(data, items))
    return content if trimmed == json.dumps(data) else trimmed
