"""HTTP client for the ShopperBuddy API. Must not import the agent package (ADR 0001)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Literal, cast

import httpx

DEFAULT_API_URL = "http://127.0.0.1:8000"
KINDS = ("token", "result", "status", "done", "error")
# Mirror the API's input rules (src/shopperbuddy/api.py) so the client never sends what it would reject.
CONVERSATION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
MAX_TEXT = 4000
API_DOWN = (
    "ShopperBuddy cannot reach its API right now. "
    "Start it with scripts/dev.sh, then reload this page."
)


@dataclass(frozen=True)
class StreamEvent:
    kind: Literal["token", "result", "status", "done", "error"]
    data: dict[str, Any]


def api_url_from_env() -> str:
    return os.environ.get("SHOPPERBUDDY_API_URL", DEFAULT_API_URL)


def parse_sse(lines: Iterable[str]) -> Iterator[StreamEvent]:
    """Turn SSE lines into events; a blank line ends one event."""
    kind = ""
    data = ""
    for line in lines:
        if line.startswith("event:"):
            kind = line[len("event:") :].strip()
        elif line.startswith("data:"):
            data = line[len("data:") :].strip()
        elif not line.strip():
            if kind in KINDS and data:
                yield StreamEvent(
                    cast(Literal["token", "result", "status", "done", "error"], kind),
                    json.loads(data),
                )
            kind, data = "", ""


REJECTED = "I can't take that message. Try rephrasing it."
STREAM_BROKE = "The connection to the assistant dropped. Please try again."


def reply_tokens(
    events: Iterable[StreamEvent], cards: list[dict[str, Any]] | None = None
) -> Iterator[str]:
    """Texts for st.write_stream: tokens as they come, an error's message, stop at done.

    `result` events are not text: their cards are appended to `cards` for the caller to draw
    (a `none` result is no card). Other kinds, such as `status`, are skipped.
    """
    try:
        for event in events:
            if event.kind == "token":
                yield event.data["text"]
            elif event.kind == "result":
                if cards is not None and event.data.get("type") != "none":
                    cards.append(event.data)
            elif event.kind == "error":
                yield event.data["message"]
                return
            elif event.kind == "done":
                return
    except httpx.HTTPStatusError as error:
        # 422: the API's guard refused the message (looks like an injection, or too long).
        yield REJECTED if error.response.status_code == 422 else STREAM_BROKE
    except httpx.HTTPError:
        yield STREAM_BROKE


class ApiClient:
    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")

    def _get(self, path: str) -> Any:
        response = httpx.get(f"{self.base_url}{path}", timeout=10)
        response.raise_for_status()
        return response.json()

    def health(self) -> str:
        """The model kind the API runs ("demo" or "openrouter")."""
        return str(self._get("/health")["model"])

    def history(self, conversation_id: str) -> list[dict[str, Any]]:
        """Items `{role, text, card}`; `card` is a card dict or None."""
        messages: list[dict[str, Any]] = self._get(f"/conversations/{conversation_id}")["messages"]
        return messages

    def conversations(self, limit: int = 3) -> list[dict[str, Any]]:
        """The newest conversations `{id, title, updated_at, last_result, about}`, newest first."""
        items: list[dict[str, Any]] = self._get(f"/conversations?limit={limit}")["conversations"]
        return items

    def suggestions(self) -> list[dict[str, str]]:
        """The Home chips `{id, label, text}`, built by the API from the catalog."""
        items: list[dict[str, str]] = self._get("/suggestions")["suggestions"]
        return items

    def get_profile(self) -> dict[str, Any]:
        profile: dict[str, Any] = self._get("/profile")
        return profile

    def put_profile(self, **fields: Any) -> dict[str, Any]:
        response = httpx.put(f"{self.base_url}/profile", json=fields, timeout=10)
        response.raise_for_status()
        profile: dict[str, Any] = response.json()
        return profile

    def send(self, conversation_id: str, text: str) -> Iterator[StreamEvent]:
        url = f"{self.base_url}/conversations/{conversation_id}/messages"
        with httpx.stream("POST", url, json={"text": text}, timeout=120) as response:
            response.raise_for_status()
            yield from parse_sse(response.iter_lines())
