"""Conversation rows (Home's last chat, the History tab): pure text helpers (the page draws the buttons)."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from cards_view import ago, day_month, md_escape, money
from price_view import Price, price_md

MAX_ROWS = 1  # Home shows the last active chat; the rest are on the History tab
TITLE_LIMIT = 40


def clean_title(title: str, limit: int = TITLE_LIMIT) -> str:
    """One line of whole words, starting with a capital: spacing collapsed, cut after the last word that fits,
    then "…"."""
    text = " ".join(title.split())
    text = text[:1].upper() + text[1:]
    if len(text) <= limit:
        return text
    head = text[: limit + 1]
    cut = head.rsplit(" ", 1)[0] if " " in head else text[:limit]
    return cut.rstrip(" ,.;:-") + "…"


def distinct_by_title(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """The newest conversation per title (case and spacing ignored); `items` come newest first."""
    seen: set[str] = set()
    kept = []
    for item in items:
        key = " ".join(item["title"].split()).casefold()
        if key not in seen:
            seen.add(key)
            kept.append(item)
    return kept


def result_line(result: dict[str, Any] | None) -> str:
    """`Sony WH-1000XM5 · €268.99 at AudioHub · price from 20 Nov`; empty with no result."""
    if not result:
        return ""
    return (
        f"{result['product_name']} · {money(result['total_cost'], result['currency'])} "
        f"at {result['shop']} · price from {day_month(result['found_on'])}"
    )


def result_md(result: dict[str, Any] | None) -> str:
    """The result line as Markdown: `Sony WH-1000XM5 · ~~€289.00~~ → **€268.99** at AudioHub · price from 20 Nov`."""
    if not result:
        return ""
    price = price_md(Price(result["total_cost"], result["currency"], result.get("reference_amount")))
    return (
        f"{md_escape(result['product_name'])} · {price} "
        f"at {md_escape(result['shop'])} · price from {day_month(result['found_on'])}"
    )


def row_label(item: dict[str, Any], now: datetime) -> str:
    """The Markdown label of one conversation row: bold title, result line, how long ago."""
    title = md_escape(clean_title(item["title"]))
    result = result_md(item["last_result"])
    when = ago(now, datetime.fromisoformat(item["updated_at"]))
    return "\n\n".join(part for part in (f"**{title}**", result, f":gray[{when}]") if part)
