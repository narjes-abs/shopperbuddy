"""UX 04: `GET /suggestions`, the chip builder and its edges."""

from __future__ import annotations

import dataclasses
import json

import httpx
from conftest import api_url  # noqa: F401  (fixture)

from shopperbuddy.catalog import Catalog, load_catalog
from shopperbuddy.profile import Profile
from shopperbuddy.suggestions import MAX_LENGTH, MAX_SUGGESTIONS, build_suggestions

FRESH = ["Best price for Sennheiser Momentum 4", "Help me choose headphones",
         "Help me choose laptops", "Help me choose running shoes"]


def texts(profile: Profile = Profile()) -> list[str]:
    return [s.text for s in build_suggestions(load_catalog(), profile)]


def test_fresh_profile_gives_the_four_sample_chips_in_order() -> None:
    assert texts() == FRESH


def test_student_discount_changes_the_deal_example_to_bose() -> None:
    assert texts(Profile(held_benefit_ids=("soundshop-student",)))[0] == "Best price for Bose QC Ultra"


def test_ids_and_label_follow_the_rules() -> None:
    items = build_suggestions(load_catalog(), Profile())
    assert [s.id for s in items] == [
        "deal-sennheiser-momentum-4", "choose-headphones", "choose-laptops", "choose-running shoes"
    ]
    assert all(s.label == s.text for s in items)


def renamed(name: str, category: str | None = None) -> Catalog:
    catalog = load_catalog()
    products = tuple(
        dataclasses.replace(p, name=name, category=category or p.category)
        if p.id == "sennheiser-momentum-4" else p
        for p in catalog.products
    )
    return dataclasses.replace(catalog, products=products)


def test_an_item_of_41_characters_is_left_out_and_40_stays() -> None:
    prefix = "Best price for "
    long = renamed("x" * (MAX_LENGTH + 1 - len(prefix)))
    got = [s.text for s in build_suggestions(long, Profile())]
    assert all(len(t) <= MAX_LENGTH for t in got)
    assert got == FRESH[1:]
    exact = renamed("x" * (MAX_LENGTH - len(prefix)))
    assert len(build_suggestions(exact, Profile())[0].text) == MAX_LENGTH


def test_never_more_than_four() -> None:
    catalog = load_catalog()
    extra = dataclasses.replace(catalog.products[0], id="extra", category="zzz")
    many = dataclasses.replace(catalog, products=(*catalog.products, extra))
    assert len(build_suggestions(many, Profile())) == MAX_SUGGESTIONS


def test_endpoint_returns_the_fresh_chips(api_url: str) -> None:  # noqa: F811
    body = httpx.get(f"{api_url}/suggestions").json()
    assert [s["text"] for s in body["suggestions"]] == FRESH
    assert all(set(s) == {"id", "label", "text"} for s in body["suggestions"])


def test_endpoint_follows_the_held_student_discount(api_url: str) -> None:  # noqa: F811
    httpx.put(f"{api_url}/profile", json={"held_benefit_ids": ["soundshop-student"]})
    first = httpx.get(f"{api_url}/suggestions").json()["suggestions"][0]
    assert first["text"] == "Best price for Bose QC Ultra"


def test_every_chip_text_leads_to_a_deal_question_or_compare(api_url: str) -> None:  # noqa: F811
    for item in httpx.get(f"{api_url}/suggestions").json()["suggestions"]:
        conversation = "chip-" + item["id"].replace(" ", "-")
        with httpx.stream("POST", f"{api_url}/conversations/{conversation}/messages",
                          json={"text": item["text"]}, timeout=60) as r:
            lines = list(r.iter_lines())
        types = [json.loads(lines[i + 1][5:])["type"]
                 for i, l in enumerate(lines) if l == "event: result"]
        assert types and types[0] in {"deal", "question", "compare"}, (item["text"], types)
