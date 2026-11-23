"""Which screen the client shows, decided from the URL (pure; the page does the drawing)."""

from __future__ import annotations

import re
from collections.abc import Mapping
from html import escape
from typing import Literal

from api_client import CONVERSATION_ID

PENDING_KEY = "pending_text"  # a message waiting to be sent on the next run
ASKED_KEY = "asked_about"  # {"c", "kind", "id", "name"}: the conversation a product page started
PRODUCT_ID = re.compile(r"[a-z0-9-]{1,64}")  # as the API's GET /products/{id}
TREND_ID = re.compile(r"[A-Za-z0-9:_-]{1,96}")  # a trend card id, e.g. live:<source>:<hash>
FROM_VIEWS = ("home", "chat", "history")

View = Literal["home", "chat", "history", "product", "trend", "onboarding"]


def route(params: Mapping[str, str], has_history: bool = False, onboarding_seen: bool = True) -> View:
    """`view=chat` with a valid `c` is chat; an old link (`c` only) is chat when it has history.

    `view=product` with a valid `p` is the product page; `view=trend` with a valid `t` is the trend page. Anything else, an invalid `c`, `p` or an
    unknown `view`, is home. Until the intro is seen, every URL shows the onboarding slides.
    """
    if not onboarding_seen:
        return "onboarding"
    if params.get("view") == "history":
        return "history"
    if params.get("view") == "trend":
        return "trend" if TREND_ID.fullmatch(params.get("t", "")) else "home"
    if params.get("view") == "product":
        return "product" if PRODUCT_ID.fullmatch(params.get("p", "")) else "home"
    conversation = params.get("c", "")
    if not CONVERSATION_ID.fullmatch(conversation):
        return "home"
    view = params.get("view")
    if view == "chat" or (view is None and has_history):
        return "chat"
    return "home"


PERSON_MARK = "👤"


def avatar_label(display_name: str | None) -> str:
    """The Home avatar: the name's first letter, upper-cased, or a plain person mark."""
    return display_name[0].upper() if display_name else PERSON_MARK


def greeting_html(display_name: str | None) -> str:
    """"Hi <name>," on its own line above the headline; empty without a name. The name is escaped."""
    return f'<p class="sb-greeting">Hi {escape(display_name)},</p>' if display_name else ""
