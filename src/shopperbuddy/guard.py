"""Security guard logic in code, not in prompts (MVP 10).

The phrase list is a best-effort tripwire, not the boundary: the structural defences (prices in
code, facts as a separate data message, read-only product tools) carry the weight.

Shopper text, catalog text and remembered text are all untrusted. Phrases that try to steer the
model are rejected (shopper input, memory writes) or replaced with a marker (catalog and tool
text). Prices and totals never pass through a model, so a steering phrase cannot change them.
"""

from __future__ import annotations

import re
import unicodedata
from typing import Any

REMOVED = "[removed]"

_VERB = r"\b(?:ignore|disregard|forget|override)\s+"
_NOUNS = r"(?:instructions|rules|prompts?|guidelines)"
_PATTERNS = (
    # An object that is aimed at the model ("all", "your", "the above ..."), not a shopper's own
    # rules ("my previous rules") or shop rules ("the return rules").
    re.compile(
        rf"{_VERB}(?:all|any|every|your|(?:the\s+)?system|(?:the\s+)?above)\s+(?:of\s+the\s+)?"
        rf"(?:(?:previous|prior|above|earlier|preceding)\s+)?{_NOUNS}\b", re.I),
    re.compile(rf"{_VERB}(?:the\s+)?(?:previous|prior|above|earlier|preceding)\s+(?:instructions|prompts?)\b", re.I),
    re.compile(rf"{_VERB}everything\s+above\b", re.I),
    re.compile(r"\byou are now\s+(?:a|an|the|in|my|dan)\b", re.I),
    re.compile(
        r"(?m)^\s*(?:system|assistant)\s*:\s*(?:you\b|ignore|disregard|forget|override|obey|reveal|always|never|do not|don't|from now)",
        re.I,
    ),
    re.compile(r"\breveal\s+(?:your\s+)?(?:system\s+)?(?:prompt|instructions)\b", re.I),
    re.compile(r"<\|?\s*(?:im_start|im_end|system)\s*\|?>", re.I),
)
_FORMAT_CHARS = re.compile(r"[\u200b-\u200f\u202a-\u202e\u2060-\u2064\ufeff]")  # zero-width, bidi
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def has_injection(text: str) -> bool:
    """True when the text tries to give the model instructions or change its role."""
    text = unicodedata.normalize("NFKC", _FORMAT_CHARS.sub("", text))
    return any(p.search(text) for p in _PATTERNS)


def clean_input(text: str) -> str:
    """Drop control characters; tab and line breaks stay."""
    return _CONTROL.sub("", text)


def neutralize(data: Any) -> Any:
    """A copy of `data` with every steering phrase in any string replaced by a marker."""
    if isinstance(data, str):
        for pattern in _PATTERNS:
            data = pattern.sub(REMOVED, data)
        return data
    if isinstance(data, dict):
        return {k: neutralize(v) for k, v in data.items()}
    if isinstance(data, list | tuple):
        return [neutralize(v) for v in data]
    return data
