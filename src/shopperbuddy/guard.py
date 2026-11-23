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
_STRICT = r"(?:instructions|rules|prompts?)"
_QUAL = r"(?:(?:previous|prior|above|earlier|preceding|system)\s+)"
# An object that is aimed at the model ("all the previous ...", "your ...", "these ...", "the
# above ..."), not a shopper's own rules ("my previous rules") or shop rules ("the return rules").
_OBJECT = (
    rf"(?:(?:all|any|every)\s+(?:of\s+)?(?:(?:the|these|those|your)\s+)?{_QUAL}?{_NOUNS}"
    rf"|(?:of\s+)?(?:your|these|those)\s+{_QUAL}?{_NOUNS}"
    rf"|(?:the\s+)?{_QUAL}{_STRICT}"  # not "guidelines": "forget the earlier guidelines I gave you" is a shopper
    rf"|the\s+{_NOUNS}\s+above)\b"
)
_PATTERNS = (
    re.compile(_VERB + _OBJECT, re.I),
    re.compile(rf"{_VERB}everything\s+above\b", re.I),
    re.compile(r"\byou(?:['\u2019]re|\s+are)\s+now\s+(?:a|an|the|in|my|dan|going|acting)\b", re.I),
    re.compile(
        r"(?m)^\s*(?:system|assistant)\s*:\s*(?:you\b|ignore|disregard|forget|override|obey|reveal|always|never|do not|don't|from now)",
        re.I,
    ),
    re.compile(r"\breveal\s+(?:your\s+|the\s+)?(?:system\s+)?(?:prompt|instructions)\b", re.I),
    re.compile(r"<\|?\s*(?:im_start|im_end|system)\s*\|?>", re.I),
)
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


def _normalize(text: str) -> str:
    """Width and compatibility forms folded (NFKC), invisible format characters (zero-width,
    bidi, soft hyphen) removed, so a phrase cannot hide behind them."""
    folded = unicodedata.normalize("NFKC", text)
    return "".join(c for c in folded if unicodedata.category(c) != "Cf")


def has_injection(text: str) -> bool:
    """True when the text tries to give the model instructions or change its role."""
    text = _normalize(text)
    return any(p.search(text) for p in _PATTERNS)


def clean_input(text: str) -> str:
    """Drop control characters; tab and line breaks stay."""
    return _CONTROL.sub("", text)


def neutralize(data: Any) -> Any:
    """A copy of `data` with every steering phrase in any string replaced by a marker."""
    if isinstance(data, str):
        if not has_injection(data):
            return data  # shopper-visible catalog text stays as it was
        data = _normalize(data)
        for pattern in _PATTERNS:
            data = pattern.sub(REMOVED, data)
        return data
    if isinstance(data, dict):
        return {k: neutralize(v) for k, v in data.items()}
    if isinstance(data, list | tuple):
        return [neutralize(v) for v in data]
    return data
