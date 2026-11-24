"""Settings the agent may edit: one registry, a change log and pending suggestions.

Every editable Settings item is one entry in `SETTINGS` (its kind and its checks). The agent's
`update_setting` tool, the suggestion endpoints and the undo all work from that one table, so a
new Settings item becomes agent-editable by adding one entry (and its field on `Profile`).

An agent change is either applied (the shopper said it in this message, see `tools.py`) or
stored as a suggestion the shopper accepts or dismisses. Every applied change is logged with the
values before and after, so it can be undone. The tables live in the app SQLite file.
"""

from __future__ import annotations

import json
import sqlite3
import unicodedata
from collections.abc import Callable, Mapping
from contextlib import closing
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Literal

from shopperbuddy.catalog import Catalog
from shopperbuddy.conversations import stamp
from shopperbuddy.guard import has_injection
from shopperbuddy.profile import MAX_LEVEL, MIN_LEVEL, Profile, ProfileStore

Kind = Literal["list", "text", "int", "bool"]
Source = Literal["user", "agent"]
OPS = ("add", "remove", "set")
TEXT_MAX = 40
LIST_MAX = 20


class SettingError(ValueError):
    """A key, op or value the registry does not allow. The message is safe to show the model."""


@dataclass(frozen=True)
class Setting:
    """One Settings item. `item` checks one list item (list) or the value (text) and returns it
    cleaned. `marks` are other profile fields set along with it."""

    key: str
    kind: Kind
    label: str
    item: Callable[[str, Catalog], str] | None = None
    low: int = 0
    high: int = 0
    marks: Mapping[str, Any] = field(default_factory=dict)


def _benefit_id(item: str, catalog: Catalog) -> str:
    known = [b.id for b in catalog.shop_benefits]
    if item not in known:
        raise SettingError(f"{item!r} is not a benefit id; known ids: {', '.join(known)}")
    return item


def _short_text(item: str, catalog: Catalog) -> str:
    text = " ".join(item.split())
    if len(text) > TEXT_MAX or any(unicodedata.category(c) == "Cc" for c in text):
        raise SettingError(f"text must be at most {TEXT_MAX} characters without control characters")
    if has_injection(text):
        raise SettingError("text looks like an instruction, not a value")
    return text


SETTINGS: dict[str, Setting] = {
    s.key: s
    for s in (
        Setting("assumption_level", "int", "Assumption level", low=MIN_LEVEL, high=MAX_LEVEL),
        Setting("held_benefit_ids", "list", "Discounts and cards you hold", _benefit_id,
                marks={"benefits_answered": True}),
        Setting("display_name", "text", "Name", _short_text),
        Setting("bank_providers", "list", "Banks", _short_text),
        Setting("memberships", "list", "Memberships and cards", _short_text),
        Setting("contracts", "list", "Contracts", _short_text),
    )
}


def describe_settings() -> str:
    """The registry as one line per key, for the tool description the model reads."""
    lines = []
    for s in SETTINGS.values():
        extra = f" {s.low}..{s.high}" if s.kind == "int" else ""
        lines.append(f"{s.key} ({s.kind}{extra}): {s.label}")
    return "; ".join(lines)


def _json_of(value: Any) -> Any:
    return list(value) if isinstance(value, tuple) else value


def snapshot(profile: Profile, fields: list[str]) -> dict[str, Any]:
    return {f: _json_of(getattr(profile, f)) for f in fields}


def restore(profile: Profile, values: Mapping[str, Any]) -> Profile:
    fields: dict[str, Any] = {k: tuple(v) if isinstance(v, list) else v for k, v in values.items()}
    return replace(profile, **fields)


def _scalar(setting: Setting, value: Any, catalog: Catalog) -> Any:
    if setting.kind == "int":
        if isinstance(value, str) and value.strip().isdigit():
            value = int(value)
        if isinstance(value, bool) or not isinstance(value, int) or not setting.low <= value <= setting.high:
            raise SettingError(f"{setting.key} must be a whole number {setting.low}..{setting.high}")
        return value
    if setting.kind == "bool":
        if not isinstance(value, bool):
            raise SettingError(f"{setting.key} must be true or false")
        return value
    if not isinstance(value, str):
        raise SettingError(f"{setting.key} must be text")
    return (setting.item(value, catalog) if setting.item else value) or None  # "" clears it


def _items(setting: Setting, value: Any, catalog: Catalog) -> list[str]:
    raw = [value] if isinstance(value, str) else value
    if not isinstance(raw, list) or not all(isinstance(i, str) for i in raw):
        raise SettingError(f"{setting.key} takes a text or a list of texts")
    check = setting.item or (lambda item, _: item)
    return [c for c in (check(i, catalog) for i in raw) if c]


def _dedupe(items: list[str]) -> list[str]:
    seen: dict[str, str] = {}
    for i in items:
        seen.setdefault(i.casefold(), i)
    return list(seen.values())


def edit(profile: Profile, key: str, op: str, value: Any, catalog: Catalog) -> Profile:
    """The profile with one change applied. Raises `SettingError` for anything not allowed."""
    setting = SETTINGS.get(key)
    if setting is None:
        raise SettingError(f"{key!r} is not a setting; known: {', '.join(SETTINGS)}")
    if op not in OPS:
        raise SettingError(f"op must be one of {', '.join(OPS)}")
    if setting.kind != "list":
        if op != "set":
            raise SettingError(f"{key} is not a list; use op 'set'")
        new: Any = _scalar(setting, value, catalog)
    else:
        items = _items(setting, value, catalog)
        current = list(getattr(profile, key))
        if op == "set":
            new_list = _dedupe(items)
        elif op == "add":
            new_list = _dedupe([*current, *items])
        else:
            gone = {i.casefold() for i in items}
            new_list = [c for c in current if c.casefold() not in gone]
            if len(new_list) == len(current):
                raise SettingError(f"nothing to remove: {value!r} is not in {key}")
        if len(new_list) > LIST_MAX:
            raise SettingError(f"{key} holds at most {LIST_MAX} items")
        new = tuple(new_list)
    try:
        return replace(profile, **{key: new, **setting.marks})
    except ValueError as problem:
        raise SettingError(str(problem)) from problem


class SettingsStore:
    """Tables `setting_meta` (who wrote a key last), `setting_suggestion` and `setting_change`."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS setting_meta (key TEXT PRIMARY KEY, source TEXT, updated_at TEXT);"
            "CREATE TABLE IF NOT EXISTS setting_suggestion (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "key TEXT, op TEXT, value TEXT, reason TEXT, status TEXT, created_at TEXT);"
            "CREATE TABLE IF NOT EXISTS setting_change (id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "key TEXT, op TEXT, value TEXT, reason TEXT, source TEXT, before TEXT, after TEXT, "
            "created_at TEXT, undone INTEGER DEFAULT 0)"
        )
        return conn

    def touch(self, keys: list[str], source: Source, now: datetime) -> None:
        with closing(self._connect()) as conn, conn:
            conn.executemany(
                "INSERT INTO setting_meta (key, source, updated_at) VALUES (?, ?, ?) "
                "ON CONFLICT(key) DO UPDATE SET source = excluded.source, updated_at = excluded.updated_at",
                [(k, source, stamp(now)) for k in keys],
            )

    def meta(self) -> dict[str, dict[str, str]]:
        with closing(self._connect()) as conn:
            return {r["key"]: {"source": r["source"], "updated_at": r["updated_at"]}
                    for r in conn.execute("SELECT * FROM setting_meta")}

    def add_suggestion(self, key: str, op: str, value: Any, reason: str, now: datetime) -> int:
        """Store a pending suggestion; the same pending one again is not stored twice."""
        encoded = json.dumps(value)
        with closing(self._connect()) as conn, conn:
            row = conn.execute(
                "SELECT id FROM setting_suggestion WHERE status = 'pending' AND key = ? AND op = ? AND value = ?",
                (key, op, encoded),
            ).fetchone()
            if row:
                return int(row["id"])
            cur = conn.execute(
                "INSERT INTO setting_suggestion (key, op, value, reason, status, created_at) "
                "VALUES (?, ?, ?, ?, 'pending', ?)",
                (key, op, encoded, reason, stamp(now)),
            )
            return int(cur.lastrowid or 0)

    @staticmethod
    def _suggestion(row: sqlite3.Row) -> dict[str, Any]:
        return {"id": row["id"], "key": row["key"], "op": row["op"], "value": json.loads(row["value"]),
                "reason": row["reason"], "created_at": row["created_at"]}

    def pending(self) -> list[dict[str, Any]]:
        with closing(self._connect()) as conn:
            rows = conn.execute("SELECT * FROM setting_suggestion WHERE status = 'pending' ORDER BY id")
            return [self._suggestion(r) for r in rows]

    def pending_one(self, suggestion_id: int) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute(
                "SELECT * FROM setting_suggestion WHERE id = ? AND status = 'pending'", (suggestion_id,)
            ).fetchone()
        return None if row is None else self._suggestion(row)

    def close_suggestion(self, suggestion_id: int, status: Literal["accepted", "dismissed"]) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE setting_suggestion SET status = ? WHERE id = ?", (status, suggestion_id))

    def log_change(
        self, key: str, op: str, value: Any, reason: str, source: Source,
        before: dict[str, Any], after: dict[str, Any], now: datetime,
    ) -> int:
        with closing(self._connect()) as conn, conn:
            cur = conn.execute(
                "INSERT INTO setting_change (key, op, value, reason, source, before, after, created_at) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (key, op, json.dumps(value), reason, source, json.dumps(before), json.dumps(after), stamp(now)),
            )
            return int(cur.lastrowid or 0)

    def change(self, change_id: int) -> dict[str, Any] | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT * FROM setting_change WHERE id = ?", (change_id,)).fetchone()
        if row is None:
            return None
        return {**dict(row), "before": json.loads(row["before"]), "after": json.loads(row["after"]),
                "value": json.loads(row["value"]), "undone": bool(row["undone"])}

    def mark_undone(self, change_id: int) -> None:
        with closing(self._connect()) as conn, conn:
            conn.execute("UPDATE setting_change SET undone = 1 WHERE id = ?", (change_id,))


class SettingsEditor:
    """Applies, suggests and undoes setting changes; the one place that writes for the agent."""

    def __init__(
        self, profiles: ProfileStore, store: SettingsStore, catalog: Catalog,
        now_fn: Callable[[], datetime],
    ) -> None:
        self.profiles, self.store, self.catalog, self.now_fn = profiles, store, catalog, now_fn

    def apply(self, key: str, op: str, value: Any, reason: str, source: Source) -> dict[str, Any]:
        """Write one change and log it; returns the `setting_changed` card. Raises `SettingError`."""
        profile = self.profiles.load()
        updated = edit(profile, key, op, value, self.catalog)
        fields = [key, *SETTINGS[key].marks]
        self.profiles.save(updated)
        now = self.now_fn()
        self.store.touch([key], source, now)
        change_id = self.store.log_change(
            key, op, value, reason, source, snapshot(profile, fields), snapshot(updated, fields), now
        )
        return card("setting_changed", change_id, key, op, value, reason)

    def suggest(self, key: str, op: str, value: Any, reason: str) -> dict[str, Any]:
        """Store a pending suggestion (checked like an apply, nothing written); returns its card."""
        edit(self.profiles.load(), key, op, value, self.catalog)
        suggestion_id = self.store.add_suggestion(key, op, value, reason, self.now_fn())
        return card("setting_suggested", suggestion_id, key, op, value, reason)

    def accept(self, suggestion_id: int) -> dict[str, Any] | None:
        """Apply a pending suggestion as the shopper's own change. None when it is not pending."""
        found = self.store.pending_one(suggestion_id)
        if found is None:
            return None
        applied = self.apply(found["key"], found["op"], found["value"], found["reason"], "user")
        self.store.close_suggestion(suggestion_id, "accepted")
        return applied

    def dismiss(self, suggestion_id: int) -> bool:
        if self.store.pending_one(suggestion_id) is None:
            return False
        self.store.close_suggestion(suggestion_id, "dismissed")
        return True

    def undo(self, change_id: int) -> Literal["done", "missing", "already"]:
        """Put the values from before the change back."""
        found = self.store.change(change_id)
        if found is None:
            return "missing"
        if found["undone"]:
            return "already"
        self.profiles.save(restore(self.profiles.load(), found["before"]))
        self.store.touch([found["key"]], "user", self.now_fn())
        self.store.mark_undone(change_id)
        return "done"


def card(kind: str, item_id: int, key: str, op: str, value: Any, reason: str) -> dict[str, Any]:
    return {"type": kind, "id": item_id, "key": key, "op": op, "value": value, "reason": reason,
            "label": SETTINGS[key].label}
