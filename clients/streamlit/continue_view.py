"""Home's "Continue" list: pure text helpers (the page draws the buttons)."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from cards_view import day_month, money

MAX_ROWS = 3


def md_escape(text: str) -> str:
    """A button label is Markdown: show the shopper's own characters as typed ($, *, _, :, ...)."""
    return re.sub(r"([\\`*_\[\]$<>~|:#])", r"\\\1", text)


def ago(now: datetime, then: datetime) -> str:
    """How long ago, in the largest whole unit; under a minute (or in the future) is "just now"."""
    seconds = int((now - then).total_seconds())
    if seconds < 60:
        return "just now"
    if seconds < 3600:
        return f"{seconds // 60} min ago"
    if seconds < 86400:
        return f"{seconds // 3600} h ago"
    return f"{seconds // 86400} d ago"


def result_line(result: dict[str, Any] | None) -> str:
    """`Sony WH-1000XM5 · €268.99 at AudioHub · price from 20 Nov`; empty with no result."""
    if not result:
        return ""
    return (
        f"{result['product_name']} · {money(result['total_cost'], result['currency'])} "
        f"at {result['shop']} · price from {day_month(result['found_on'])}"
    )


def row_label(item: dict[str, Any], now: datetime) -> str:
    """The Markdown label of one conversation row: bold title, result line, how long ago."""
    title = md_escape(item["title"])
    result = md_escape(result_line(item["last_result"]))
    when = ago(now, datetime.fromisoformat(item["updated_at"]))
    return "\n\n".join(part for part in (f"**{title}**", result, f":gray[{when}]") if part)
