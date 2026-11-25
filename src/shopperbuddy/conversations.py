"""Conversation index: one row per conversation in the app SQLite file (UX 01).

The index is only a list for the shopper to find a conversation again. The messages
stay in the threads file. A title is the shopper's own words: never log it.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from langchain_core.messages import HumanMessage

TITLE_MAX = 60
CUT = "…"


def title_of(text: str) -> str:
    """The first shopper message, white space collapsed, at most 60 characters."""
    flat = " ".join(text.split())
    return flat if len(flat) <= TITLE_MAX else flat[: TITLE_MAX - 1] + CUT


def stamp(moment: datetime) -> str:
    """UTC, whole seconds, with a Z: `2026-11-22T17:03:11Z`."""
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def last_result_of(card: dict[str, Any]) -> dict[str, str] | None:
    """What a deal or compare card says, copied as strings; nothing is computed.

    A compare card gives its best fit; with none it gives None (nothing to remember).
    """
    if card.get("type") == "deal":
        best = card["best"]
        result = {
            "type": "deal",
            "product_name": card["product"]["name"],
            "total_cost": best["total_cost"],
            "currency": card["currency"],
            "shop": best["shop"],
            "found_on": best["found_on"],
        }
        others = card.get("others") or []
        if others and card.get("saving") not in (None, "0.00"):  # the deal card's own reference
            result |= {"reference_amount": others[0]["total_cost"], "saving_amount": card["saving"]}
        return result
    if card.get("type") == "compare":
        item = next((i for i in card["items"] if i["best_fit"]), None)
        if item is None:
            return None
        return {
            "type": "compare",
            "product_name": item["product"]["name"],
            "total_cost": item["total_cost"],
            "currency": card["currency"],
            "shop": item["shop"],
            "found_on": item["deal"]["best"]["found_on"],
        }
    return None


class ConversationIndex:
    """Table `conversations(id, title, created_at, updated_at, last_result, about)`."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute(
            "CREATE TABLE IF NOT EXISTS conversations ("
            "id TEXT PRIMARY KEY, title TEXT NOT NULL, created_at TEXT NOT NULL, "
            "updated_at TEXT NOT NULL, last_result TEXT, about TEXT)"
        )
        return conn

    def touch(
        self,
        conversation_id: str,
        first_message: str,
        now: datetime,
        about: dict[str, str] | None = None,
    ) -> None:
        """Start of a turn: a new row with the title (and `about`), or a newer `updated_at`.

        `about` counts on the first message only: an existing row keeps the one it started with.
        """
        moment = stamp(now)
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO conversations (id, title, created_at, updated_at, about) "
                "VALUES (?, ?, ?, ?, ?) "
                "ON CONFLICT(id) DO UPDATE SET updated_at = excluded.updated_at",
                (conversation_id, title_of(first_message), moment, moment, json.dumps(about) if about else None),
            )

    def exists(self, conversation_id: str) -> bool:
        with closing(self._connect()) as conn:
            return conn.execute("SELECT 1 FROM conversations WHERE id = ?", (conversation_id,)).fetchone() is not None

    def about_of(self, conversation_id: str) -> dict[str, str] | None:
        """The item the conversation started with, `{kind, id, name}`, or None."""
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT about FROM conversations WHERE id = ?", (conversation_id,)).fetchone()
        about: dict[str, str] | None = json.loads(row[0]) if row and row[0] else None
        return about

    def set_last_result(self, conversation_id: str, result: dict[str, str]) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute(
                "UPDATE conversations SET last_result = ? WHERE id = ?",
                (json.dumps(result), conversation_id),
            )

    def fill_missing(
        self, found: Iterable[tuple[str, str, datetime, dict[str, str] | None]]
    ) -> None:
        """Rows for `(id, first message, last activity, last result)` the table lacks."""
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "INSERT OR IGNORE INTO conversations "
                "(id, title, created_at, updated_at, last_result) VALUES (?, ?, ?, ?, ?)",
                [
                    (cid, title_of(text), stamp(at), stamp(at), json.dumps(res) if res else None)
                    for cid, text, at, res in found
                ],
            )

    def ids(self) -> set[str]:
        with closing(self._connect()) as conn:
            return {row[0] for row in conn.execute("SELECT id FROM conversations")}

    def recent(self, limit: int) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute(
                "SELECT id, title, updated_at, last_result, about FROM conversations "
                "ORDER BY updated_at DESC, rowid DESC LIMIT ?",
                (limit,),
            ).fetchall()
        return [
            {
                "id": cid,
                "title": title,
                "updated_at": updated,
                "last_result": json.loads(result) if result else None,
                "about": json.loads(about) if about else None,
            }
            for cid, title, updated, result, about in rows
        ]


def first_shopper_text(messages: Iterable[object]) -> str | None:
    return next((str(m.content) for m in messages if isinstance(m, HumanMessage)), None)
