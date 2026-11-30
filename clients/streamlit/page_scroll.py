"""Per-page scroll keys: a new page opens at its top, a rerun of the same page keeps its scroll."""

from __future__ import annotations

import json
from collections.abc import Mapping


VIEW_IDS = ("p", "t", "c")  # the query params that make a page a different page of the same view


def view_key(view: str, params: Mapping[str, str]) -> str:
    """Which page this is: the view plus the product, trend or conversation it shows."""
    return "|".join([view, *(f"{k}={params.get(k, '')}" for k in VIEW_IDS)])


def scroll_script(key: str, to_end: bool) -> str:
    """Open a new page at its top (a chat at its newest message); a rerun of the same page keeps its scroll.

    `.stMain` is the one page scroller and keeps its offset across reruns, so without this a page opened
    from a long chat starts where the chat was scrolled to."""
    target = "m.scrollHeight" if to_end else "0"
    return (
        "<script>(() => { const key = " + json.dumps(key) + ";"
        " if (window.sbPageKey === key) return; window.sbPageKey = key;"
        " for (const ms of [0, 300, 900, 1800]) setTimeout(() => {"
        " const m = document.querySelector('.stMain'); if (window.sbPageKey === key) m?.scrollTo(0, " + target + "); }, ms);"
        " })()</script>"
    )
