"""Country and currency from the client's locale (`Accept-Language`); nothing is asked."""

from __future__ import annotations

from typing import NamedTuple


class Region(NamedTuple):
    country: str
    currency: str


# Small on purpose: the sample catalog is in one currency; a country not listed is not guessed.
CURRENCY_OF = {
    "US": "USD", "GB": "GBP", "DE": "EUR", "FR": "EUR", "ES": "EUR", "IT": "EUR",
    "NL": "EUR", "AT": "EUR", "IE": "EUR", "CA": "CAD", "AU": "AUD",
}


def region_of(accept_language: str | None) -> Region | None:
    """The first language tag with a region, e.g. `de-DE,de;q=0.9` -> DE, EUR; else None."""
    for part in (accept_language or "").split(","):
        tag = part.split(";")[0].strip()
        pieces = tag.replace("_", "-").split("-")
        if len(pieces) >= 2 and len(pieces[-1]) == 2:
            country = pieces[-1].upper()
            return Region(country, CURRENCY_OF[country]) if country in CURRENCY_OF else None
    return None
