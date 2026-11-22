"""Which screen the client shows, decided from the URL (pure; the page does the drawing)."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Literal

from api_client import CONVERSATION_ID

View = Literal["home", "chat", "history"]


def route(params: Mapping[str, str], has_history: bool = False) -> View:
    """`view=chat` with a valid `c` is chat; an old link (`c` only) is chat when it has history.

    Anything else, an invalid `c` or an unknown `view`, is home.
    """
    if params.get("view") == "history":
        return "history"
    conversation = params.get("c", "")
    if not CONVERSATION_ID.fullmatch(conversation):
        return "home"
    view = params.get("view")
    if view == "chat" or (view is None and has_history):
        return "chat"
    return "home"
