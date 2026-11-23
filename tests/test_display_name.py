"""UX 14: the Shopper's display name and the intro-seen flag in the profile (API seam)."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import pytest
from conftest import ScriptedChatModel
from fastapi.testclient import TestClient
from langchain_core.messages import BaseMessage
from test_api import RaisingChatModel, make_settings, parse_sse

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel

SONY = "Best price for Sony WH-1000XM5"


def client_for(tmp_path: Path) -> TestClient:
    return TestClient(create_app(make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo"))


def test_a_fresh_profile_has_no_name_and_the_intro_unseen(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        body = client.get("/profile").json()
    assert body["display_name"] is None
    assert body["onboarding_seen"] is False


def test_the_name_is_trimmed_and_survives_a_new_app_on_the_same_files(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        put = client.put("/profile", json={"display_name": "  Mia  "})
    assert put.json()["display_name"] == "Mia"
    with client_for(tmp_path) as again:
        assert again.get("/profile").json()["display_name"] == "Mia"


def test_an_empty_name_clears_it_and_a_missing_name_leaves_it(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        client.put("/profile", json={"display_name": "Mia"})
        client.put("/profile", json={"assumption_level": 2})
        assert client.get("/profile").json()["display_name"] == "Mia"
        client.put("/profile", json={"display_name": "   "})
        assert client.get("/profile").json()["display_name"] is None
        client.put("/profile", json={"display_name": "Mia"})
        client.put("/profile", json={"display_name": ""})
        assert client.get("/profile").json()["display_name"] is None


@pytest.mark.parametrize("name", ["x" * 41, "Mi\na", "Mi\x00a", "\tMia\tx\x07"])
def test_a_long_name_or_one_with_control_characters_is_refused(tmp_path: Path, name: str) -> None:
    with client_for(tmp_path) as client:
        assert client.put("/profile", json={"display_name": name}).status_code == 422
        assert client.get("/profile").json()["display_name"] is None


def test_names_of_one_and_forty_characters_are_kept(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        for name in ("M", "x" * 40):
            assert client.put("/profile", json={"display_name": name}).json()["display_name"] == name
        assert client.put("/profile", json={"display_name": " " + "y" * 40 + " "}).status_code == 200


def test_onboarding_seen_is_stored_and_must_be_a_real_bool(tmp_path: Path) -> None:
    with client_for(tmp_path) as client:
        assert client.put("/profile", json={"onboarding_seen": "yes"}).status_code == 422
        assert client.put("/profile", json={"onboarding_seen": 1}).status_code == 422
        assert client.put("/profile", json={"onboarding_seen": True}).json()["onboarding_seen"] is True
        assert client.put("/profile", json={"onboarding_seen": False}).json()["onboarding_seen"] is False


class SeenModel(ScriptedChatModel):
    seen: list[list[BaseMessage]] = []

    def _generate(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        self.seen.append(list(messages))
        return super()._generate(messages, *args, **kwargs)

    def _stream(self, messages: list[BaseMessage], *args: Any, **kwargs: Any) -> Any:
        self.seen.append(list(messages))
        return super()._stream(messages, *args, **kwargs)


def test_the_model_never_receives_the_name(tmp_path: Path) -> None:
    model = SeenModel(script=["Here you go.", "Here you go."], seen=[])
    app = create_app(make_settings(tmp_path), model, "demo")
    with TestClient(app) as client:
        client.put("/profile", json={"display_name": "Mia", "benefits_answered": True})
        response = client.post("/conversations/c1/messages", json={"text": SONY})
    assert parse_sse(response.text)
    assert model.seen
    assert "Mia" not in " ".join(str(m.content) for call in model.seen for m in call)


def test_the_log_of_a_turn_never_holds_the_name(tmp_path: Path, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    app = create_app(make_settings(tmp_path), RaisingChatModel(), "demo")
    with TestClient(app) as client:
        client.put("/profile", json={"display_name": "Mia"})
        client.post("/conversations/c1/messages", json={"text": SONY})
        client.get("/profile")
    assert caplog.records
    assert "Mia" not in caplog.text
