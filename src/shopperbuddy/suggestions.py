"""Suggestion chips for Home: one general starter per capability. A tap fills the ask bar with the starter; the
shopper finishes the sentence and sends it. The label's bold words carry the capability's colour (client CSS)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Suggestion:
    id: str
    label: str  # Markdown: the bold words are the capability
    text: str  # what goes into the ask bar


SUGGESTIONS: tuple[Suggestion, ...] = (
    Suggestion("choose", "Help me **choose a product** …", "Help me choose "),
    Suggestion("deal", "Find the **best deal** for …", "Find the best deal for "),
)
