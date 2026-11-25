"""The Streamlit client's API reader: pure SSE parsing and the live test API (conftest)."""

from __future__ import annotations

from collections.abc import Iterator
from typing import Any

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
        {"role": "shopper", "text": "hello", "card": None, "advice": False},
        {"role": "assistant", "text": reply, "card": None, "advice": False},
    ]


def test_history_of_unknown_conversation_is_empty(api_url: str) -> None:
    assert ApiClient(api_url).history("nobody") == []


def test_parse_sse_yields_result_event() -> None:
    lines = ["event: result", 'data: {"type": "deal", "n": 1}', ""]
    assert list(parse_sse(lines)) == [StreamEvent("result", {"type": "deal", "n": 1})]


def test_reply_tokens_collects_result_cards_and_keeps_streaming() -> None:
    events = [
        StreamEvent("token", {"text": "Hi"}),
        StreamEvent("result", {"type": "deal"}),
        StreamEvent("token", {"text": "!"}),
        StreamEvent("done", {"conversation_id": "c", "model": "demo"}),
    ]
    cards: list[dict[str, Any]] = []
    assert list(reply_tokens(events, cards)) == ["Hi", "!"]
    assert cards == [{"type": "deal"}]


def test_reply_tokens_skips_status_and_keeps_going_until_done() -> None:
    events = [
        StreamEvent("token", {"text": "a"}),
        StreamEvent("status", {"phase": "searching"}),
        StreamEvent("token", {"text": "b"}),
        StreamEvent("done", {"conversation_id": "c", "model": "demo"}),
        StreamEvent("token", {"text": "c"}),
    ]
    assert "".join(reply_tokens(events)) == "ab"


def test_reply_tokens_does_not_collect_none_results() -> None:
    cards: list[dict[str, Any]] = []
    events = [
        StreamEvent("result", {"type": "none", "message": "x"}),
        StreamEvent("result", {"type": "deal"}),
        StreamEvent("done", {"conversation_id": "c", "model": "demo"}),
    ]
    assert list(reply_tokens(events, cards)) == []
    assert cards == [{"type": "deal"}]


def test_parse_sse_yields_status_events() -> None:
    lines = ["event: status", 'data: {"phase": "searching"}', ""]
    assert list(parse_sse(lines)) == [StreamEvent("status", {"phase": "searching"})]


def test_stream_result_card_and_history_card_from_live_api(api_url: str) -> None:
    client = ApiClient(api_url)
    events = list(client.send("cards1", "Best price for Sony WH-1000XM5"))
    (card,) = [e.data for e in events if e.kind == "result"]
    assert card["type"] == "question"
    assert [m["card"] for m in client.history("cards1") if m["card"]] == [card]


def test_get_and_put_profile(api_url: str) -> None:
    client = ApiClient(api_url)
    assert client.get_profile()["benefits_answered"] is False
    updated = client.put_profile(held_benefit_ids=[], benefits_answered=True)
    assert updated["benefits_answered"] is True
    assert client.get_profile()["benefits_answered"] is True


def test_reply_tokens_says_a_rejected_message_in_plain_words() -> None:
    from api_client import REJECTED

    def rejected() -> Iterator[StreamEvent]:
        request = httpx.Request("POST", "http://x/conversations/c/messages")
        raise httpx.HTTPStatusError("422", request=request, response=httpx.Response(422, request=request))
        yield  # pragma: no cover

    assert list(reply_tokens(rejected())) == [REJECTED]
    assert REJECTED == "I can't take that message. Try rephrasing it."


def test_send_with_about_sends_the_product_id_and_the_history_reports_it(api_url: str) -> None:
    client = ApiClient(api_url)
    about = {"kind": "product", "id": "sony-wh1000xm5"}
    list(client.send("about1", "Is it comfy?", about))
    _, _, found = client.conversation("about1")
    assert found == {"kind": "product", "id": "sony-wh1000xm5", "name": "Sony WH-1000XM5"}


def test_conversation_without_about_reports_none(api_url: str) -> None:
    client = ApiClient(api_url)
    list(client.send("about2", "hello"))
    assert client.conversation("about2")[2] is None


def test_models_is_none_when_the_panel_answers_403(monkeypatch: Any) -> None:
    def forbidden(url: str, **kwargs: Any) -> httpx.Response:
        return httpx.Response(403, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", forbidden)
    assert ApiClient("http://x").models() is None


def test_models_is_none_when_the_panel_is_off(api_url: str) -> None:
    assert ApiClient(api_url).models() is None


def test_models_lists_active_and_choices_when_the_panel_is_on(panel_api_url: str) -> None:
    body = ApiClient(panel_api_url).models()
    assert body is not None
    assert body["active"]["id"] == "start-model"
    assert [c["id"] for c in body["choices"]] == ["start-model", "pass-model", "fail-model"]


def test_switch_model_returns_the_check_result_on_409_without_raising(
    panel_api_url: str,
) -> None:
    status, result = ApiClient(panel_api_url).switch_model("fail-model")
    assert (status, result["reason"]) == (409, "no_tool_call")


def test_switch_model_answers_200_with_the_new_active_model(panel_api_url: str) -> None:
    status, result = ApiClient(panel_api_url).switch_model("pass-model")
    assert status == 200 and result["active"]["id"] == "pass-model"
