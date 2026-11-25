"""Profile: one Shopper's saved settings, kept in the app SQLite file."""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

MIN_LEVEL = 1
MAX_LEVEL = 5


@dataclass(frozen=True)
class Profile:
    """assumption_level: 1 ask more .. 5 assume more."""

    assumption_level: int = 3
    held_benefit_ids: tuple[str, ...] = ()
    benefits_answered: bool = False
    country: str = ""
    currency: str = ""
    profile_facts_asked: bool = False
    display_name: str | None = None  # local only: never sent to the model, never logged
    onboarding_seen: bool = False
    bank_providers: tuple[str, ...] = ()
    memberships: tuple[str, ...] = ()  # e.g. "PAYBACK", "Amazon Prime"
    contracts: tuple[str, ...] = ()  # e.g. "mobile plan", "electricity"

    def __post_init__(self) -> None:
        if not MIN_LEVEL <= self.assumption_level <= MAX_LEVEL:
            raise ValueError(
                f"assumption_level must be {MIN_LEVEL}..{MAX_LEVEL}, got {self.assumption_level}"
            )


class ProfileStore:
    """Table `profile(key, value)` holding JSON values; one Shopper, no login."""

    def __init__(self, path: Path) -> None:
        self._path = path

    @property
    def path(self) -> Path:
        return self._path

    def _connect(self) -> sqlite3.Connection:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self._path)
        conn.execute("CREATE TABLE IF NOT EXISTS profile (key TEXT PRIMARY KEY, value TEXT)")
        return conn

    def load(self) -> Profile:
        with closing(self._connect()) as conn:
            return self._read(conn)

    def save(self, profile: Profile) -> None:
        with closing(self._connect()) as conn, conn:
            self._write(conn, profile)

    def update(self, change: Callable[[Profile], Profile]) -> tuple[Profile, Profile]:
        """Read, change and write the profile in one write transaction; returns (before, after).

        Two writers at once (say two tool calls of one step) each see the other's edit: a plain
        load then save would let the later save drop the earlier one. An error in `change`
        writes nothing.
        """
        with closing(self._connect()) as conn:
            conn.execute("BEGIN IMMEDIATE")  # takes the write lock before the read
            try:
                before = self._read(conn)
                after = change(before)
                self._write(conn, after)
            except BaseException:
                conn.rollback()
                raise
            conn.commit()
        return before, after

    @staticmethod
    def _read(conn: sqlite3.Connection) -> Profile:
        stored = {k: json.loads(v) for k, v in conn.execute("SELECT key, value FROM profile")}
        defaults = Profile()
        return Profile(
            assumption_level=stored.get("assumption_level", defaults.assumption_level),
            held_benefit_ids=tuple(stored.get("held_benefit_ids", defaults.held_benefit_ids)),
            benefits_answered=stored.get("benefits_answered", defaults.benefits_answered),
            country=stored.get("country", defaults.country),
            currency=stored.get("currency", defaults.currency),
            profile_facts_asked=stored.get("profile_facts_asked", defaults.profile_facts_asked),
            display_name=stored.get("display_name", defaults.display_name),
            onboarding_seen=stored.get("onboarding_seen", defaults.onboarding_seen),
            bank_providers=tuple(stored.get("bank_providers", defaults.bank_providers)),
            memberships=tuple(stored.get("memberships", defaults.memberships)),
            contracts=tuple(stored.get("contracts", defaults.contracts)),
        )

    @staticmethod
    def _write(conn: sqlite3.Connection, profile: Profile) -> None:
        rows = {
            "assumption_level": profile.assumption_level,
            "held_benefit_ids": list(profile.held_benefit_ids),
            "benefits_answered": profile.benefits_answered,
            "country": profile.country,
            "currency": profile.currency,
            "profile_facts_asked": profile.profile_facts_asked,
            "display_name": profile.display_name,
            "onboarding_seen": profile.onboarding_seen,
            "bank_providers": list(profile.bank_providers),
            "memberships": list(profile.memberships),
            "contracts": list(profile.contracts),
        }
        conn.executemany(
            "INSERT INTO profile (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            [(k, json.dumps(v)) for k, v in rows.items()],
        )
