"""Flow screens through the API: result cards in the stream, card history, profile endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient
from test_api import make_settings, parse_sse

from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel

SONY = "Best price for Sony WH-1000XM5"


def demo_client(tmp_path: Path) -> TestClient:
    app = create_app(make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo")
    return TestClient(app)


def post(client: TestClient, text: str, conversation_id: str = "c1") -> list[tuple[str, Any]]:
    response = client.post(f"/conversations/{conversation_id}/messages", json={"text": text})
    return parse_sse(response.text)


def results(events: list[tuple[str, Any]]) -> list[dict[str, Any]]:
    return [data for name, data in events if name == "result"]


def test_fresh_profile_gets_a_question_result_before_tokens(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        events = post(client, SONY)
    names = [name for name, _ in events]
    assert [d["type"] for d in results(events)] == ["question"]
    assert names[:2] == ["status", "result"]
    assert "token" in names
    assert names.index("token") > max(i for i, n in enumerate(names) if n == "result")
    assert names[-1] == "done"


def test_no_discounts_gives_audiohub_deal_card(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, SONY)
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        events = post(client, "No discounts")
    (card,) = results(events)
    assert card["type"] == "deal"
    assert card["best"]["shop"] == "AudioHub"
    assert card["best"]["total_cost"] == "268.99"


def test_held_student_benefit_gives_soundshop_deal_card(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        post(client, SONY)
        client.put(
            "/profile", json={"held_benefit_ids": ["soundshop-student"], "benefits_answered": True}
        )
        events = post(client, "I have the student discount")
    (card,) = results(events)
    assert card["best"]["shop"] == "SoundShop"
    assert card["best"]["total_cost"] == "259.00"


def test_flight_headphones_give_a_compare_card(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        events = post(client, "Headphones for flights under €300")
    (card,) = results(events)
    assert card["type"] == "compare"
    assert len(card["items"]) == 4
    assert sum(1 for i in card["items"] if i["best_fit"]) == 1
    airpods = next(i for i in card["items"] if "AirPods Max" in i["product"]["name"])
    assert airpods["over_budget"] is True


def test_unknown_product_ends_as_none_and_says_it_is_not_in_the_sample_catalog(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        events = post(client, "Best price for a Zorblax 9000")
    assert [r["type"] for r in results(events)] == ["none"]
    text = "".join(data["text"] for name, data in events if name == "token")
    assert "not in the sample catalog" in text
    (done,) = [data for name, data in events if name == "done"]
    assert done["outcome"] == "none"


def test_history_keeps_cards_after_a_restart(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    model = DemoChatModel(catalog=load_catalog())
    with TestClient(create_app(settings, model, "demo")) as client_a:
        client_a.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        client_a.post("/conversations/c1/messages", json={"text": SONY})
    with TestClient(create_app(settings, model, "demo")) as client_b:
        items = client_b.get("/conversations/c1").json()["messages"]
    card_items = [i for i in items if i["card"] is not None]
    assert [i["card"]["type"] for i in card_items] == ["deal"]
    assert card_items[0]["role"] == "assistant"
    assert card_items[0]["text"] == ""
    assert items[0] == {"role": "shopper", "text": SONY, "card": None, "advice": False}
    assert all(i["text"] or i["card"] for i in items)


def test_get_profile_shape(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        body = client.get("/profile").json()
    assert body["assumption_level"] == 3
    assert body["held_benefit_ids"] == []
    assert body["benefits_answered"] is False
    assert body["country"] == "DE"
    assert body["currency"] == "EUR"
    assert body["display_name"] is None
    assert body["onboarding_seen"] is False
    assert {"id": "soundshop-student", "name": "Student discount", "shop": "SoundShop", "label": "SoundShop student discount · €40 off"} in body[
        "available_benefits"
    ]


def test_put_profile_merges_fields_and_persists(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        put = client.put("/profile", json={"assumption_level": 2})
        got = client.get("/profile").json()
    assert put.status_code == 200
    assert put.json() == got
    assert got["assumption_level"] == 2
    assert got["benefits_answered"] is False


def test_put_profile_rejects_bad_input(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        unknown = client.put("/profile", json={"held_benefit_ids": ["nope"]})
        high = client.put("/profile", json={"assumption_level": 6})
        low = client.put("/profile", json={"assumption_level": 0})
        after = client.get("/profile").json()
    assert unknown.status_code == 422
    assert high.status_code == 422
    assert low.status_code == 422
    assert after["assumption_level"] == 3
    assert after["held_benefit_ids"] == []


def test_put_profile_rejects_bool_level_and_drops_duplicate_ids(tmp_path: Path) -> None:
    # Review R2.
    with demo_client(tmp_path) as client:
        boolean = client.put("/profile", json={"assumption_level": True})
        client.put("/profile", json={"held_benefit_ids": ["soundshop-student"] * 3})
        after = client.get("/profile").json()
    assert boolean.status_code == 422
    assert after["held_benefit_ids"] == ["soundshop-student"]


def test_assumption_level_four_skips_the_question(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        client.put("/profile", json={"assumption_level": 4})
        events = post(client, SONY, "fresh")
    assert [d["type"] for d in results(events)] == ["deal"]


def deal_card_for(tmp_path: Path, text: str, held: list[str]) -> dict[str, Any]:
    with demo_client(tmp_path) as client:
        client.put("/profile", json={"held_benefit_ids": held, "benefits_answered": True})
        (card,) = results(post(client, text))
    return card


def test_clashing_coupons_at_one_shop_use_only_the_better_one(tmp_path: Path) -> None:
    # AudioHub has two public coupons that do not stack: BLACKWEEK 15.00 and WELCOME 10.00.
    card = deal_card_for(tmp_path, SONY, [])
    coupons = [b["description"] for b in card["breakdown"] if b["description"].startswith("Coupon")]
    assert coupons == ["Coupon BLACKWEEK"]
    assert card["best"]["total_cost"] == "268.99"  # 279.00 + 4.99 - 15.00
    assert card["unconfirmed_stacking"] is False


def test_the_product_page_lists_the_clashing_coupon_as_not_applied(tmp_path: Path) -> None:
    with demo_client(tmp_path) as client:
        benefits = client.get("/products/sony-wh1000xm5").json()["benefits"]
    applied = {b["name"]: b["applied"] for b in benefits if b["kind"] == "deal"}
    assert applied == {"BLACKWEEK": True, "WELCOME": False}


PEGASUS = "Best price for Nike Pegasus 41"


def test_unconfirmed_stacking_is_flagged_when_two_benefits_have_no_stacking_rule(
    tmp_path: Path,
) -> None:
    # ShoeBox 124.95 + 5.95 shipping. Held club coupon 5.00 alone: 125.90. With the card
    # cashback (2 % of 119.95 = 2.39, rounded down) as well, 123.51: cheaper, but unconfirmed.
    both = deal_card_for(tmp_path, PEGASUS, ["shoebox-club", "shoebox-card"])
    assert both["best"]["shop"] == "ShoeBox"
    assert both["best"]["total_cost"] == "125.90"
    assert both["unconfirmed_stacking"] is True


def test_one_benefit_alone_is_not_flagged_and_no_benefit_costs_more(tmp_path: Path) -> None:
    club = deal_card_for(tmp_path / "a", PEGASUS, ["shoebox-club"])
    assert (club["best"]["total_cost"], club["unconfirmed_stacking"]) == ("125.90", False)
    none = deal_card_for(tmp_path / "b", PEGASUS, [])
    assert (none["best"]["total_cost"], none["unconfirmed_stacking"]) == ("130.90", False)


def test_a_deal_turn_fits_the_shipped_iteration_limit(tmp_path: Path) -> None:
    from dataclasses import replace

    from shopperbuddy.config import load_settings

    shipped = load_settings(Path("config/shopperbuddy.toml"), env={}).iteration_limit
    settings = replace(make_settings(tmp_path), iteration_limit=shipped)
    app = create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")
    with TestClient(app) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        first = post(client, SONY)
        again = post(client, SONY, "c2")
    assert shipped == 12
    assert [d["type"] for d in results(first)] == ["deal"]
    (cached,) = results(again)
    assert cached["cached"] is True and cached["best"]["total_cost"] == "268.99"
    assert first[-1][0] == "done" and again[-1][0] == "done"
