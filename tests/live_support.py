"""Helpers for the opt-in live-model suite: the gate and the behaviour checks.

The live tests (`test_live_model.py`) call the real model through OpenRouter. They run only when
`SHOPPERBUDDY_LIVE=1` and `OPENROUTER_API_KEY` is set; nothing here prints the key.
"""

from __future__ import annotations

import re
from collections.abc import Iterator, Mapping
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

SWITCH = "SHOPPERBUDDY_LIVE"
KEY = "OPENROUTER_API_KEY"

_AMOUNT = r"(\d+(?:[.,]\d{1,2})?)"
_MONEY = re.compile(
    rf"(?:€|EUR)\s*{_AMOUNT}|{_AMOUNT}\s*(?:€|EUR|euros?)\b|\b(\d+[.,]\d{{2}})\b", re.IGNORECASE
)  # a number beside a currency, or any bare amount with two decimals


def live_skip_reason(env: Mapping[str, str]) -> str | None:
    """Why the live tests are skipped, or None when they may run. Never contains the key."""
    if env.get(SWITCH) != "1":
        return f"live-model tests are opt-in: set {SWITCH}=1 to run them"
    if not env.get(KEY):
        return f"live-model tests need {KEY} in the environment"
    return None


def _number(text: str) -> Decimal | None:
    try:
        return Decimal(text.replace(",", "."))
    except InvalidOperation:
        return None


def _strings(value: Any) -> Iterator[str]:
    if isinstance(value, str):
        yield value
    elif isinstance(value, Mapping):
        for v in value.values():
            yield from _strings(v)
    elif isinstance(value, list | tuple):
        for v in value:
            yield from _strings(v)


def invented_prices(text: str, card: Mapping[str, Any]) -> list[str]:
    """Amounts in `text` (beside €, EUR or euro, or bare with two decimals) not found in `card`."""
    known = {n for s in _strings(card) if (n := _number(s)) is not None}
    found = [next(g for g in m.groups() if g) for m in _MONEY.finditer(text)]
    return [f for f in found if _number(f) not in known]


def has_arrival_date(card: Mapping[str, Any]) -> bool:
    """The deal card names the arrival day as an ISO date."""
    best = card.get("best")
    raw = best.get("arrives_on") if isinstance(best, Mapping) else None
    try:
        date.fromisoformat(str(raw))
    except ValueError:
        return False
    return True
