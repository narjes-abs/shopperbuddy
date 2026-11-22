"""Backend Should fixes from the review of 7bf6813: R2 cached deal and the benefits question,
R3 `Catalog.sample` fails closed, R7 choice text, R8 profile ids checked against the app's catalog."""

from __future__ import annotations

import json
from dataclasses import replace
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_api import make_settings

from shopperbuddy.api import create_app
from shopperbuddy.catalog import Catalog, load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import make_tools

SONY = "sony-wh1000xm5"
NOW = datetime(2026, 11, 21, 12, 0, tzinfo=UTC)


def call(tools: list[Any], name: str, **args: str) -> dict[str, Any]:
    tool = next(t for t in tools if t.name == name)
    result: dict[str, Any] = json.loads(tool.invoke(args))
    return result


def test_r2_cached_deal_is_a_miss_when_the_profile_would_be_asked(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    tools = make_tools(load_catalog(), store, lambda: date(2026, 11, 21), now_fn=lambda: NOW)
    call(tools, "save_deal", product_id=SONY)
    assert call(tools, "get_cached_deal", product_id=SONY)["type"] == "deal"
    store.save(Profile(benefits_answered=False))  # the shopper reset the question
    assert call(tools, "get_cached_deal", product_id=SONY) == {
        "type": "cache_miss",
        "product_id": SONY,
    }


def test_r3_catalog_is_not_a_sample_unless_it_says_so() -> None:
    assert load_catalog().sample is True
    assert replace(load_catalog(), sample=False).sample is False
    fields = {f: getattr(load_catalog(), f) for f in Catalog.__dataclass_fields__ if f != "sample"}
    assert Catalog(**fields).sample is False


def test_r7_choice_text_reads_as_english(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "app.sqlite")
    tools = make_tools(load_catalog(), store, lambda: date(2026, 11, 21))
    result = call(tools, "compute_total_cost", product_id="nike-pegasus-41")
    texts = [c["label"] for c in result["choices"]]
    assert "I have a card cashback" not in texts
    assert "I have a cashback card" in texts


def test_r8_profile_ids_are_checked_against_the_apps_catalog(tmp_path: Path) -> None:
    base = load_catalog()
    own = replace(base, shop_benefits=base.shop_benefits[:1])
    app = create_app(make_settings(tmp_path), DemoChatModel(catalog=own), "demo", catalog=own)
    other = base.shop_benefits[1].id
    with TestClient(app) as client:
        assert client.put("/profile", json={"held_benefit_ids": [other]}).status_code == 422
        ok = client.put("/profile", json={"held_benefit_ids": [base.shop_benefits[0].id]})
        assert ok.status_code == 200
