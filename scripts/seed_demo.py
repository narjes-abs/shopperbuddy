"""Fill the running app with sample data, as if one shopper had used it for a while.

Writes only through the public HTTP API, the same calls the Streamlit client makes:

    uv run python scripts/seed_demo.py                # seed http://127.0.0.1:8000
    uv run python scripts/seed_demo.py --reset        # take the seeded Settings back out
    uv run python scripts/seed_demo.py --api http://127.0.0.1:8100

The shopper is fictional ("Alex"). Running it twice gives the same state: every seeded chat has
a fixed id starting with `seed-demo-` (the tag), and a chat that already has messages is skipped.
The chats are made by sending real messages with the Demo runner, so cards and titles are real.
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass, field
from typing import Any

import httpx

DEFAULT_API = "http://127.0.0.1:8000"
TAG = "seed-demo-"
DEMO_BACKEND = "demo"
TIMEOUT_S = 60.0
Api = Any  # an httpx.Client with a base_url, or Starlette's TestClient in the tests

NAME = "Alex"
LOCALE = "de-DE"  # sets country DE and currency EUR
BALANCED = 3  # the client's "Balanced" assumption level
LISTS: dict[str, list[str]] = {
    "bank_providers": ["Revolut", "DKB"],
    "memberships": ["PAYBACK", "Amazon Prime"],
    "contracts": ["Vodafone mobile", "Telekom internet"],
}
# Answered once, as on the onboarding benefits step; without it a deal stops at that question.
HELD_BENEFITS = ["shoebox-club"]

# Each chat: its id after the tag, then the shopper's messages in order.
CHATS: dict[str, list[str]] = {
    "sennheiser": ["Best price for Sennheiser Momentum 4"],
    "running-shoes": [
        "Help me choose running shoes for a marathon",
        "Find the best deal for HOKA Clifton 9",  # what the client sends after "This one"
    ],
    "sony": ["Best price for Sony WH-1000XM5"],
    "flight-headphones": ["Headphones for flights under 300"],
    "macbook": ["Best price for MacBook Air 13 M3"],
}

# Wanted but not reachable through the public API today (reported, never faked).
SKIPPED = {
    "memories": "the API has no create call (only GET, PATCH, DELETE /memories) and the Demo "
    "runner never calls `remember`; 'prefers over-ear headphones' and 'budget under 250 €' "
    "need a POST /memories first",
    "chat dates": "the API stamps every message with the current time, so all seeded chats are dated today",
}


@dataclass
class Report:
    done: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)

    def lines(self) -> list[str]:
        return [f"seeded: {d}" for d in self.done] + [f"skipped: {s}" for s in self.skipped]


class SeedError(RuntimeError):
    pass


def check(response: Any) -> Any:
    if response.status_code >= 400:
        raise SeedError(f"{response.request.method} {response.request.url.path}: "
                        f"{response.status_code} {response.text}")
    return response.json() if response.content else None


def events(response: Any) -> list[tuple[str, dict[str, Any]]]:
    """The server-sent events of one turn, in order."""
    found = []
    for block in response.text.strip().split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line.removeprefix("event: ")
            elif line.startswith("data: "):
                data = line.removeprefix("data: ")
        if name:
            found.append((name, json.loads(data) if data else {}))
    return found


def send(client: Api, chat_id: str, text: str) -> dict[str, Any]:
    """One shopper message; the turn's `done` event. Fails unless the Demo runner answered."""
    response = client.post(f"/conversations/{chat_id}/messages", json={"text": text})
    if response.status_code >= 400:
        raise SeedError(f"{chat_id}: {response.status_code} {response.text}")
    turn = events(response)
    if errors := [data for name, data in turn if name == "error"]:
        raise SeedError(f"{chat_id}: {errors[0].get('message')}")
    done = next((data for name, data in turn if name == "done"), None)
    if done is None:
        raise SeedError(f"{chat_id}: the turn did not finish")
    if done.get("model") != DEMO_BACKEND:  # someone switched the runner during the seed
        raise SeedError(f"{chat_id}: answered by {done.get('model')!r}, not the Demo runner")
    return done


def has_messages(client: Api, chat_id: str) -> bool:
    return bool(check(client.get(f"/conversations/{chat_id}"))["messages"])


def merged(current: list[str], wanted: list[str]) -> list[str]:
    have = {c.casefold() for c in current}
    return current + [w for w in wanted if w.casefold() not in have]


def seed_profile(client: Api, report: Report) -> None:
    profile = check(client.get("/profile"))
    changes: dict[str, Any] = {}
    if not profile.get("display_name"):
        changes["display_name"] = NAME
    elif profile["display_name"] != NAME:
        report.skipped.append(f"name: kept the existing name {profile['display_name']!r}")
    if (profile.get("country"), profile.get("currency")) != ("DE", "EUR"):
        changes["locale"] = LOCALE
    if profile.get("assumption_level") != BALANCED:
        changes["assumption_level"] = BALANCED
    if not profile.get("onboarding_seen"):
        changes["onboarding_seen"] = True
    if not profile.get("benefits_answered"):
        changes["benefits_answered"] = True
    offered = {b["id"] for b in profile.get("available_benefits", [])}
    held = merged(profile.get("held_benefit_ids", []), [b for b in HELD_BENEFITS if b in offered])
    if held != profile.get("held_benefit_ids", []):
        changes["held_benefit_ids"] = held
    for key, wanted in LISTS.items():
        if key not in profile:
            report.skipped.append(f"{key}: the profile has no such field yet")
            continue
        if (new := merged(profile[key], wanted)) != profile[key]:
            changes[key] = new
    if changes:
        check(client.put("/profile", json=changes))
    report.done.append(f"profile: {NAME}, DE/EUR, Balanced, benefits {HELD_BENEFITS}, " + ", ".join(
        f"{k} {LISTS[k]}" for k in LISTS if k in profile
    ) + ("" if changes else " (already there)"))


def seed_chats(client: Api, report: Report) -> None:
    for slug, messages in CHATS.items():
        chat_id = TAG + slug
        if has_messages(client, chat_id):
            report.done.append(f"chat {chat_id} (already there)")
            continue
        outcomes = [send(client, chat_id, text).get("outcome") for text in messages]
        report.done.append(f"chat {chat_id}: {' / '.join(messages)} -> {outcomes}")


def with_demo_runner(client: Api, report: Report) -> None:
    """Seed the chats with the Demo runner, then switch back to the runner that was active."""
    models = check(client.get("/models"))
    before = models["active"]
    if before["backend"] == DEMO_BACKEND:
        seed_chats(client, report)
        return
    demo = next((c for c in models["choices"] if c["backend"] == DEMO_BACKEND), None)
    if not models.get("panel") or demo is None:
        report.skipped.append("chats: the Demo runner is not active and cannot be switched on "
                              "(developer panel off or no Demo choice)")
        return
    check(client.put("/models/active", json={"id": demo["id"]}))
    try:
        seed_chats(client, report)
    finally:
        back = client.put("/models/active", json={"id": before["id"]})
        if back.status_code >= 400:
            raise SeedError(f"could not switch back to {before['label']}: {back.status_code} "
                            f"{back.text}. The Demo runner is still active; switch in the app.")


def reset(client: Api, report: Report) -> None:
    """Take out only what the seed put in: its list items, and the name if it is still Alex."""
    profile = check(client.get("/profile"))
    changes: dict[str, Any] = {}
    if profile.get("display_name") == NAME:
        changes["display_name"] = ""
    for key, seeded in LISTS.items():
        if key in profile:
            gone = {s.casefold() for s in seeded}
            if (kept := [v for v in profile[key] if v.casefold() not in gone]) != profile[key]:
                changes[key] = kept
    if (held := [b for b in profile.get("held_benefit_ids", []) if b not in HELD_BENEFITS]) != profile.get(
        "held_benefit_ids", []
    ):
        changes["held_benefit_ids"] = held
    if changes:
        check(client.put("/profile", json=changes))
    report.done.append(f"reset profile: removed {sorted(changes) or 'nothing'}")
    report.skipped.append(f"reset chats: the API has no delete call; the {TAG}* chats stay")
    report.skipped.append("reset level and country: their earlier values are not known, left as they are")


def seed(client: Api, reset_only: bool = False) -> Report:
    report = Report()
    if reset_only:
        reset(client, report)
        return report
    seed_profile(client, report)
    with_demo_runner(client, report)
    report.skipped.extend(f"{k}: {why}" for k, why in SKIPPED.items())
    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--api", default=DEFAULT_API, help=f"API base URL (default {DEFAULT_API})")
    parser.add_argument("--reset", action="store_true", help="remove only what this script seeded")
    args = parser.parse_args(argv)
    try:
        with httpx.Client(base_url=args.api, timeout=TIMEOUT_S) as client:
            report = seed(client, reset_only=args.reset)
    except (httpx.HTTPError, SeedError) as problem:
        print(f"seed failed: {problem}", file=sys.stderr)
        return 1
    print("\n".join(report.lines()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
