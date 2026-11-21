"""The Streamlit client's API reader: pure SSE parsing and the live test API (conftest)."""

from __future__ import annotations

from collections.abc import Iterator

import httpx
from api_client import STREAM_BROKE, ApiClient, StreamEvent, parse_sse, reply_tokens


def test_parse_sse_yields_token_then_done() -> None:
    lines = [
        "event: token",
        'data: {"text": "Hi"}',
        "",
        "event: done",
        'data: {"conversation_id": "c", "model": "demo"}',
        "",
    ]
    assert list(parse_sse(lines)) == [
        StreamEvent("token", {"text": "Hi"}),
        StreamEvent("done", {"conversation_id": "c", "model": "demo"}),
    ]


def test_reply_tokens_yields_texts_and_stops_at_done() -> None:
    events = [
        StreamEvent("token", {"text": "Hi "}),
        StreamEvent("token", {"text": "there"}),
        StreamEvent("done", {"conversation_id": "c", "model": "demo"}),
        StreamEvent("token", {"text": "never"}),
    ]
    assert list(reply_tokens(events)) == ["Hi ", "there"]


def test_reply_tokens_yields_error_message_and_stops() -> None:
    events = [StreamEvent("error", {"message": "boom"}), StreamEvent("token", {"text": "x"})]
    assert list(reply_tokens(events)) == ["boom"]


def test_reply_tokens_survives_a_dropped_connection() -> None:
    def dropping() -> Iterator[StreamEvent]:
        yield StreamEvent("token", {"text": "Hi"})
        raise httpx.ReadError("dropped")

    assert list(reply_tokens(dropping())) == ["Hi", STREAM_BROKE]


def test_health_reports_model_kind(api_url: str) -> None:
    assert ApiClient(api_url).health() == "demo"


def test_send_streams_tokens_then_done_and_history_keeps_both(api_url: str) -> None:
    client = ApiClient(api_url)
    events = list(client.send("abc", "hello"))
    assert events[-1].kind == "done"
    reply = "".join(e.data["text"] for e in events if e.kind == "token")
    assert "Demo model" in reply
    assert client.history("abc") == [
        {"role": "shopper", "text": "hello"},
        {"role": "assistant", "text": reply},
    ]


def test_history_of_unknown_conversation_is_empty(api_url: str) -> None:
    assert ApiClient(api_url).history("nobody") == []
