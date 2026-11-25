"""HTTP client for the ShopperBuddy API. Must not import the agent package (ADR 0001)."""

from __future__ import annotations

import json
import os
import re
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from typing import Any, Literal, cast
from urllib.parse import quote

import httpx

DEFAULT_API_URL = "http://127.0.0.1:8000"
KINDS = ("token", "result", "status", "done", "error", "partial_result", "budget_hit", "final",
         "setting_changed", "setting_suggested")
# Mirror the API's input rules (src/shopperbuddy/api.py) so the client never sends what it would reject.
CONVERSATION_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
API_DOWN = (
    "ShopperBuddy cannot reach its API right now. "
    "Start it with scripts/dev.sh, then reload this page."
)


class TrendEnded(Exception):
    """The offer behind a trend card has ended (the API answered 410)."""


# The plain stream (ADR 0003) and the progress stream (docs/progress-stream.md) share one parser.
Kind = Literal["token", "result", "status", "done", "error", "partial_result", "budget_hit", "final",
               "setting_changed", "setting_suggested"]


@dataclass(frozen=True)
class StreamEvent:
    kind: Kind
    data: dict[str, Any]


def api_url_from_env() -> str:
    return os.environ.get("SHOPPERBUDDY_API_URL", DEFAULT_API_URL)


def __getattr__(name: str) -> Any:
    """`MAX_TEXT`: the API's `[chat] max_message_chars`, read from GET /health on each import, so
    the backend config is the one source. None (no cap here; the API still answers 422) while
    the API is down."""
    if name != "MAX_TEXT":
        raise AttributeError(name)
    try:
        return int(httpx.get(f"{api_url_from_env()}/health", timeout=5).json()["max_message_chars"])
    except (httpx.HTTPError, KeyError, TypeError, ValueError):
        return None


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
                    cast(Kind, kind),
                    json.loads(data),
                )
            kind, data = "", ""


PROGRESS = "?progress=true"
PROGRESS_KINDS = ("status", "partial_result", "budget_hit", "setting_changed", "setting_suggested", "final")
REJECTED = "I can't take that message. Try rephrasing it."
STREAM_BROKE = "The connection to the assistant dropped. Please try again."


def reply_tokens(
    events: Iterable[StreamEvent],
    cards: list[dict[str, Any]] | None = None,
    on_progress: Callable[[StreamEvent], None] | None = None,
) -> Iterator[str]:
    """Texts for st.write_stream: tokens as they come, an error's message, stop at done or final.

    `result` and `partial_result` events are not text: their cards are appended to `cards` for the caller to
    draw (a `none` result is no card). `status`, `partial_result`, `budget_hit` and `final` also go to
    `on_progress`, so the page can show what is ready while the reply is written.
    """
    try:
        for event in events:
            if on_progress is not None and event.kind in PROGRESS_KINDS:
                on_progress(event)
            if event.kind == "token":
                yield event.data["text"]
            elif event.kind in ("result", "partial_result"):
                card = event.data if event.kind == "result" else event.data["card"]
                if cards is not None and card.get("type") != "none":
                    cards.append(card)
            elif event.kind == "error":
                yield event.data["message"]
                return
            elif event.kind in ("done", "final"):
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
        """Items `{role, text, card, advice}`; `card` is a card dict or None, `advice` marks general advice."""
        return self.conversation(conversation_id)[0]

    def conversation(
        self, conversation_id: str
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None, dict[str, Any] | None]:
        """The history items, the open quick question card (`pending_question`) and `about`
        (`{kind, id, name}`, the item the conversation started with); each None when absent."""
        body = self._get(f"/conversations/{conversation_id}")
        messages: list[dict[str, Any]] = body["messages"]
        pending: dict[str, Any] | None = body.get("pending_question")
        about: dict[str, Any] | None = body.get("about")
        return messages, pending, about

    def conversations(self, limit: int = 3) -> list[dict[str, Any]]:
        """The newest conversations `{id, title, updated_at, last_result, about}`, newest first."""
        items: list[dict[str, Any]] = self._get(f"/conversations?limit={limit}")["conversations"]
        return items

    def suggestions(self) -> list[dict[str, str]]:
        """The Home chips `{id, label, text}`: one general starter per capability."""
        items: list[dict[str, str]] = self._get("/suggestions")["suggestions"]
        return items

    def product(self, product_id: str) -> dict[str, Any] | None:
        """The product page body `{product, deal, offers, benefits, prompts}`; None when unknown (404)."""
        response = httpx.get(f"{self.base_url}/products/{product_id}", timeout=10)
        if response.status_code == 404:
            return None
        response.raise_for_status()
        body: dict[str, Any] = response.json()
        return body

    def trends(self) -> dict[str, Any] | None:
        """The trend set `{cards, source, built_at, stale}`; None on any HTTP error or bad body,
        because the section is optional and Home just leaves it out."""
        try:
            response = httpx.get(f"{self.base_url}/trends", timeout=10)
            response.raise_for_status()
            body = response.json()
        except (httpx.HTTPError, ValueError):
            return None
        if not isinstance(body, dict) or not isinstance(body.get("cards"), list):
            return None
        result: dict[str, Any] = body
        return result

    def trend(self, trend_id: str) -> dict[str, Any] | None:
        """One trend card; None when unknown (404). Raises `TrendEnded` for an offer that has ended (410)."""
        response = httpx.get(f"{self.base_url}/trends/{quote(trend_id, safe=':')}", timeout=10)
        if response.status_code in (404, 422):  # 422: an id the API refuses is just unknown
            return None
        if response.status_code == 410:
            raise TrendEnded
        response.raise_for_status()
        body = response.json()
        card = body.get("card") if isinstance(body, dict) else None
        return card if isinstance(card, dict) else None

    def get_profile(self) -> dict[str, Any]:
        profile: dict[str, Any] = self._get("/profile")
        return profile

    def memories(self) -> list[dict[str, Any]]:
        """What the assistant remembers: `{id, scope, subject, text, confidence, saved_at}` each, newest first."""
        items: list[dict[str, Any]] = self._get("/memories")["items"]
        return items

    def forget_memory(self, memory_id: int) -> None:
        response = httpx.delete(f"{self.base_url}/memories/{int(memory_id)}", timeout=10)
        response.raise_for_status()

    def settings(self) -> list[dict[str, Any]]:
        """Each editable setting `{key, kind, label, value, source, updated_at}`; `source` is who changed it last."""
        items: list[dict[str, Any]] = self._get("/settings")["items"]
        return items

    def setting_suggestions(self) -> list[dict[str, Any]]:
        """Pending agent suggestions `{id, key, op, value, reason, created_at}`."""
        items: list[dict[str, Any]] = self._get("/settings/suggestions")["suggestions"]
        return items

    def _post(self, path: str) -> None:
        httpx.post(f"{self.base_url}{path}", timeout=10).raise_for_status()

    def accept_suggestion(self, suggestion_id: int) -> None:
        self._post(f"/settings/suggestions/{int(suggestion_id)}/accept")

    def dismiss_suggestion(self, suggestion_id: int) -> None:
        self._post(f"/settings/suggestions/{int(suggestion_id)}/dismiss")

    def undo_change(self, change_id: int) -> None:
        self._post(f"/settings/changes/{int(change_id)}/undo")

    def put_profile(self, **fields: Any) -> dict[str, Any]:
        response = httpx.put(f"{self.base_url}/profile", json=fields, timeout=10)
        response.raise_for_status()
        profile: dict[str, Any] = response.json()
        return profile

    def models(self) -> dict[str, Any] | None:
        """`{active, choices, panel}`, or None when the developer panel is off or unreachable."""
        try:
            body: dict[str, Any] = self._get("/models")
        except httpx.HTTPError:
            return None
        return body if body.get("panel") else None

    def switch_model(self, model_id: str) -> tuple[int, dict[str, Any]]:
        """Check and switch. 200 -> (200, {active, check}); 409 -> (409, check result with `reason`).

        Up to two probes of `check_timeout_s` each, so the timeout is generous.
        """
        response = httpx.put(f"{self.base_url}/models/active", json={"id": model_id}, timeout=45)
        if response.status_code not in (200, 409):
            response.raise_for_status()
        result: dict[str, Any] = response.json()
        return response.status_code, result

    def _stream(self, path: str, body: dict[str, Any]) -> Iterator[StreamEvent]:
        with httpx.stream("POST", f"{self.base_url}{path}", json=body, timeout=120) as response:
            response.raise_for_status()
            yield from parse_sse(response.iter_lines())

    def send(
        self, conversation_id: str, text: str, about: dict[str, str] | None = None, progress: bool = False
    ) -> Iterator[StreamEvent]:
        """`about` is `{kind, id}` on a conversation's first message; the server loads the item. With `progress`
        the API sends the progress stream (docs/progress-stream.md)."""
        body: dict[str, Any] = {"text": text}
        if about is not None:
            body["about"] = about
        return self._stream(f"/conversations/{conversation_id}/messages{PROGRESS if progress else ''}", body)

    def answer(self, conversation_id: str, choice: str, progress: bool = False) -> Iterator[StreamEvent]:
        """Answer the open quick question with a choice id; the reply streams like `send`."""
        return self._stream(f"/conversations/{conversation_id}/answer{PROGRESS if progress else ''}", {"choice": choice})
