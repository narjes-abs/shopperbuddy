"""The Settings tab (view=settings): the one place for settings, using the profile and memory APIs the chat uses."""

from __future__ import annotations

from typing import Any

import httpx
import pytest
from streamlit.testing.v1 import AppTest

from api_client import ApiClient
from test_streamlit_app import APP, SONY, ask_sony, page_text, run_app
from views import route


def open_settings_tab(api_url: str, monkeypatch: pytest.MonkeyPatch) -> AppTest:
    monkeypatch.setenv("SHOPPERBUDDY_API_URL", api_url)
    at = AppTest.from_file(APP, default_timeout=30)
    at.query_params["view"] = "settings"
    return at.run()


def button(at: AppTest, key: str) -> Any:
    return next(b for b in at.button if b.key == key)


def captions(at: AppTest) -> str:
    return " ".join(str(c.value) for c in at.caption)


def test_route_view_settings_is_the_settings_tab() -> None:
    assert route({"view": "settings"}, False) == "settings"


def test_the_tab_groups_every_setting_under_headings(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    at = open_settings_tab(api_url, monkeypatch)
    assert not at.exception
    text = page_text(at)
    for heading in ("You", "Banks", "Memberships and cards", "Contracts", "What I remember about you", "App"):
        assert f'<div class="sb-section">{heading}' in text
    assert button(at, "tab-settings").proto.type == "primary"


def test_a_list_the_agent_changed_last_carries_buddys_mark(api_url: str, monkeypatch: pytest.MonkeyPatch) -> None:
    real = ApiClient.settings

    def agent_banks(self: ApiClient) -> list[dict[str, Any]]:
        return [{**i, "source": "agent"} if i["key"] == "bank_providers" else i for i in real(self)]

    monkeypatch.setattr(ApiClient, "settings", agent_banks)
    text = page_text(open_settings_tab(api_url, monkeypatch))
    assert '<div class="sb-section">Banks<span class="sb-agent-mark"' in text
    assert '<div class="sb-section">Contracts</div>' in text


def test_a_pending_suggestion_shows_at_the_top_of_its_list_and_check_accepts_it(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    accepted: list[int] = []
    pending = [{"id": 5, "key": "memberships", "op": "add", "value": "PAYBACK", "reason": "", "created_at": ""}]
    monkeypatch.setattr(ApiClient, "setting_suggestions", lambda self: [] if accepted else pending)
    monkeypatch.setattr(ApiClient, "accept_suggestion", lambda self, i: accepted.append(i))
    at = open_settings_tab(api_url, monkeypatch)
    assert '<span class="sb-suggested">PAYBACK</span>' in page_text(at)
    at = button(at, "settings-accept-5").click().run()
    assert accepted == [5] and "sb-suggested" not in page_text(at).split("</style>")[-1]


def test_remembered_facts_show_escaped_and_forget_deletes_through_the_memory_api(
    api_url: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    forgotten: list[int] = []
    fact = {"id": 7, "scope": "profile", "subject": "", "text": "Avoids *Brand X*", "confidence": 1.0, "saved_at": "x"}
    monkeypatch.setattr(ApiClient, "memories", lambda self: [] if forgotten else [fact])
    monkeypatch.setattr(ApiClient, "forget_memory", lambda self, memory_id: forgotten.append(memory_id))
    at = open_settings_tab(api_url, monkeypatch)
    assert "Avoids \\*Brand X\\*" in page_text(at)
    at = button(at, "settings-forget-memory-7").click().run()
    assert forgotten == [7]
    assert "Nothing yet" in captions(at)


def test_api_client_reads_and_forgets_memories(api_url: str) -> None:
    client = ApiClient(api_url)
    assert client.memories() == []
    with pytest.raises(httpx.HTTPStatusError):
        client.forget_memory(999)
