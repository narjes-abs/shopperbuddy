"""Profile store: one Shopper's saved settings in the app SQLite file."""

from __future__ import annotations

from pathlib import Path

import pytest

from shopperbuddy.profile import Profile, ProfileStore


def test_missing_file_loads_defaults(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "data" / "app.sqlite")
    assert store.load() == Profile(assumption_level=3, held_benefit_ids=(), benefits_answered=False)
    assert store.load().display_name is None
    assert store.load().onboarding_seen is False


def test_saved_profile_survives_a_new_store(tmp_path: Path) -> None:
    path = tmp_path / "data" / "app.sqlite"
    saved = Profile(assumption_level=5, held_benefit_ids=("student", "club"), benefits_answered=True)
    ProfileStore(path).save(saved)
    assert ProfileStore(path).load() == saved


def test_save_twice_keeps_the_latest(tmp_path: Path) -> None:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(assumption_level=1))
    store.save(Profile(assumption_level=2, held_benefit_ids=("a",)))
    assert store.load() == Profile(assumption_level=2, held_benefit_ids=("a",))


@pytest.mark.parametrize("level", [0, 6])
def test_assumption_level_outside_1_to_5_is_rejected(level: int) -> None:
    with pytest.raises(ValueError, match="assumption_level"):
        Profile(assumption_level=level)
