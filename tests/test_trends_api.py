"""UX 12b: GET /trends, the trend cards the picker chose from the sample catalog."""

from __future__ import annotations

from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

from fastapi.testclient import TestClient
from test_api import fake_model, make_settings

from shopperbuddy.api import create_app
from shopperbuddy.profile import ProfileStore

TODAY = date(2026, 11, 21)
NOW = datetime(2026, 11, 21, 9, 30, tzinfo=UTC)
FRESH = ["sample:sennheiser-momentum-4", "sample:sony-wh1000xm5", "sample:lenovo-yoga-slim-7"]


def trends_client(
    tmp_path: Path, held: tuple[str, ...] = (), max_per_category: int | None = None
) -> TestClient:
    settings = make_settings(tmp_path)
    if max_per_category is not None:
        settings = replace(settings, trends=replace(settings.trends, max_per_category=max_per_category))
    store = ProfileStore(settings.app_path)
    store.save(replace(store.load(), held_benefit_ids=held, benefits_answered=True))
    app = create_app(
        settings, fake_model(), "demo", now_fn=lambda: NOW, today_fn=lambda: TODAY
    )
    return TestClient(app)


def cards_by_id(body: dict[str, object]) -> dict[str, dict[str, object]]:
    return {c["id"]: c for c in body["cards"]}  # type: ignore[attr-defined]


def test_fresh_profile_gets_three_cards_in_order(tmp_path: Path) -> None:
    with trends_client(tmp_path) as client:
        body = client.get("/trends").json()
    assert [c["id"] for c in body["cards"]] == FRESH
    assert (body["source"], body["stale"]) == ("sample", False)


def test_fresh_cards_carry_amount_shop_saving_and_deal(tmp_path: Path) -> None:
    with trends_client(tmp_path) as client:
        cards = client.get("/trends").json()["cards"]
    assert [(c["amount"], c["shop"]) for c in cards] == [
        ("238.99", "AudioHub"), ("268.99", "AudioHub"), ("899.00", "CityElectro"),
    ]
    assert [c["reasons"][0] for c in cards] == [
        {"kind": "saving", "amount": amount, "against": "next_shop"}
        for amount in ("30.01", "21.00", "30.00")
    ]
    deal = {"kind": "deal", "name": "BLACKWEEK"}
    assert [deal in c["reasons"] for c in cards] == [True, True, False]
    assert [c["score"]["total"] for c in cards] == ["0.60", "0.44", "0.36"]


def test_no_card_for_bose_macbook_or_shoes(tmp_path: Path) -> None:
    with trends_client(tmp_path) as client:
        cards = client.get("/trends").json()["cards"]
    assert not {"sample:bose-qc-ultra", "sample:macbook-air-13-m3"} & {c["id"] for c in cards}
    assert all(c["category"] != "running-shoes" and "shoe" not in c["id"] for c in cards)


def test_student_discount_brings_in_bose_and_drops_sony(tmp_path: Path) -> None:
    with trends_client(tmp_path, held=("soundshop-student",)) as client:
        cards = client.get("/trends").json()["cards"]
    assert [c["id"] for c in cards] == [
        "sample:sennheiser-momentum-4", "sample:bose-qc-ultra", "sample:lenovo-yoga-slim-7",
    ]
    bose = cards[1]
    assert (bose["amount"], bose["shop"]) == ("239.00", "SoundShop")
    assert bose["reasons"][0] == {"kind": "saving", "amount": "39.99", "against": "next_shop"}
    assert {"kind": "your_benefit", "name": "Student discount"} in bose["reasons"]


def test_one_per_category_keeps_sennheiser_and_lenovo(tmp_path: Path) -> None:
    for held in ((), ("soundshop-student",)):
        with trends_client(tmp_path / str(len(held)), held=held, max_per_category=1) as client:
            ids = [c["id"] for c in client.get("/trends").json()["cards"]]
        assert ids == ["sample:sennheiser-momentum-4", "sample:lenovo-yoga-slim-7"]


def test_amount_equals_the_product_pages_best_total(tmp_path: Path) -> None:
    for held in ((), ("soundshop-student",)):
        with trends_client(tmp_path / str(len(held)), held=held) as client:
            for card in client.get("/trends").json()["cards"]:
                detail = client.get(f"/products/{card['target']['id']}").json()
                assert card["amount"] == detail["deal"]["best"]["total_cost"]


def test_built_at_is_the_clock_and_cards_expire_a_day_later(tmp_path: Path) -> None:
    with trends_client(tmp_path) as client:
        body = client.get("/trends").json()
    assert datetime.fromisoformat(body["built_at"]) == NOW
    assert body["cards"]
    for card in body["cards"]:
        assert datetime.fromisoformat(card["expires_at"]) == NOW + timedelta(hours=24)


def test_every_card_is_marked_sample_with_the_shared_fields(tmp_path: Path) -> None:
    with trends_client(tmp_path) as client:
        cards = client.get("/trends").json()["cards"]
    for card in cards:
        assert card["sample"] is True and card["amount_label"] == "total_cost"
        assert card["summary"] is None and card["kind"] == "product"
        assert card["ends_on"] is None and card["currency"] == "EUR"
        assert card["target"] == {"kind": "product", "id": card["id"].removeprefix("sample:")}
        assert card["source"] == {
            "id": "sample", "name": "Sample catalog", "url": None, "fetched_at": None,
        }
        assert card["picture"]["image"] is None and card["picture"]["icon"]
        assert card["found_on"]
        assert not any(r["kind"] == "ends" for r in card["reasons"])


def test_a_product_sold_by_one_shop_has_no_reference_and_no_card() -> None:
    from shopperbuddy.catalog import load_catalog
    from shopperbuddy.profile import Profile
    from shopperbuddy.trends import TrendRules, catalog_candidates, pick

    base = load_catalog()
    sony = [o for o in base.offers if o.offer.product_id == "sony-wh1000xm5"]
    rest = tuple(o for o in base.offers if o.offer.product_id != "sony-wh1000xm5")
    catalog = replace(base, offers=(*rest, sony[0]))
    candidates = catalog_candidates(catalog, Profile(), TODAY, NOW)
    assert next(c for c in candidates if c.id == "sample:sony-wh1000xm5").reference is None
    picked = pick(candidates, TrendRules(), TODAY)
    assert {line.id: line.result for line in picked.report}["sample:sony-wh1000xm5"] == (
        "no_reference_price"
    )
