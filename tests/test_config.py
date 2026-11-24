"""Settings loading: TOML file plus environment, parsed once."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path
from typing import cast

import pytest

from shopperbuddy.config import load_settings

TOML = """
[model]
name = "openai/gpt-4o-mini"
base_url = "https://example.test/v1"

[agent]
iteration_limit = 10
system_prompt = "Be brief."

[paths]
threads = "data/threads.sqlite"
"""


def write_config(tmp_path: Path, text: str = TOML) -> Path:
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    path = config_dir / "shopperbuddy.toml"
    path.write_text(text)
    return path


def test_load_settings_reads_file_and_no_key(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={})
    assert settings.model_name == "openai/gpt-4o-mini"
    assert settings.iteration_limit == 10
    assert settings.model_api_key is None


def test_load_settings_reads_key_from_env(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={"OPENROUTER_API_KEY": "k"})
    assert settings.model_api_key == "k"


def test_empty_key_counts_as_no_key(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={"OPENROUTER_API_KEY": ""})
    assert settings.model_api_key is None


def test_relative_threads_path_resolves_against_the_config_files_folder(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={})
    assert settings.threads_path == tmp_path / "config" / "data" / "threads.sqlite"


def test_app_path_defaults_to_data_app_sqlite_when_not_configured(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={})
    assert settings.app_path == tmp_path / "config" / "data" / "app.sqlite"


def test_app_path_reads_paths_app(tmp_path: Path) -> None:
    text = TOML.replace("[paths]\n", '[paths]\napp = "var/other.sqlite"\n')
    settings = load_settings(write_config(tmp_path, text), env={})
    assert settings.app_path == tmp_path / "config" / "var" / "other.sqlite"


def test_default_config_file_has_app_path() -> None:
    settings = load_settings(env={})
    assert settings.app_path.parts[-2:] == ("data", "app.sqlite")


def test_missing_model_name_names_the_key(tmp_path: Path) -> None:
    text = TOML.replace('name = "openai/gpt-4o-mini"\n', "")
    with pytest.raises(ValueError, match=r"model\.name"):
        load_settings(write_config(tmp_path, text), env={})


def test_pricing_thresholds_default_when_table_absent(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={})
    assert (settings.big_saving_share, settings.big_saving_amount) == (
        Decimal("0.15"),
        Decimal("50"),
    )


def test_pricing_table_overrides_thresholds(tmp_path: Path) -> None:
    text = TOML + '\n[pricing]\nbig_saving_share = "0.2"\nbig_saving_amount = "75"\n'
    settings = load_settings(write_config(tmp_path, text), env={})
    assert (settings.big_saving_share, settings.big_saving_amount) == (
        Decimal("0.2"),
        Decimal("75"),
    )


def test_default_config_is_found_in_the_working_directory(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    write_config(tmp_path)
    monkeypatch.chdir(tmp_path)
    settings = load_settings(env={})
    assert settings.model_name == "openai/gpt-4o-mini"
    assert settings.threads_path == tmp_path / "config" / "data" / "threads.sqlite"


def test_check_timeout_defaults_to_15_and_reads_the_file(tmp_path: Path) -> None:
    assert load_settings(write_config(tmp_path), env={}).model_check_timeout_s == 15.0
    other = tmp_path / "other"
    other.mkdir()
    text = TOML.replace('base_url = "https://example.test/v1"', 'base_url = "x"\ncheck_timeout_s = 5')
    assert load_settings(write_config(other, text), env={}).model_check_timeout_s == 5.0


@pytest.mark.parametrize("value", ["0", "-1", '"x"', "true"])
def test_check_timeout_must_be_a_positive_number(tmp_path: Path, value: str) -> None:
    text = TOML.replace('base_url = "https://example.test/v1"', f'base_url = "x"\ncheck_timeout_s = {value}')
    with pytest.raises(ValueError, match="check_timeout_s must be a number above 0"):
        load_settings(write_config(tmp_path, text), env={})


def test_check_timeout_accepts_a_small_positive_value(tmp_path: Path) -> None:
    text = TOML.replace('base_url = "https://example.test/v1"', 'base_url = "x"\ncheck_timeout_s = 0.5')
    assert load_settings(write_config(tmp_path, text), env={}).model_check_timeout_s == 0.5


def test_choices_and_panel_default_to_empty_and_false(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={})
    assert (settings.model_choices, settings.developer_panel) == ((), False)


def test_choices_and_panel_are_read_in_order(tmp_path: Path) -> None:
    text = TOML + """
[[model.choices]]
id = "a/one"
label = "One"
backend = "openrouter"

[[model.choices]]
id = "demo"
label = "Demo model"
backend = "demo"

[developer]
panel = true
"""
    settings = load_settings(write_config(tmp_path, text), env={})
    assert [(c.id, c.label, c.backend) for c in settings.model_choices] == [
        ("a/one", "One", "openrouter"),
        ("demo", "Demo model", "demo"),
    ]
    assert settings.developer_panel is True


CLI_CHOICES = """
[[model.choices]]
id = "sonnet"
label = "Claude CLI"
backend = "claude_cli"
"""


def test_start_names_the_choice_to_start_with(tmp_path: Path) -> None:
    text = TOML.replace('base_url = "https://example.test/v1"', 'base_url = "x"\nstart = "sonnet"') + CLI_CHOICES
    settings = load_settings(write_config(tmp_path, text), env={})
    assert settings.model_start == "sonnet"
    assert settings.start_choice is not None and settings.start_choice.backend == "claude_cli"


def test_start_defaults_to_none(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path, TOML + CLI_CHOICES), env={})
    assert (settings.model_start, settings.start_choice) == (None, None)


def test_start_that_is_not_a_choice_is_a_config_error_naming_it(tmp_path: Path) -> None:
    text = TOML.replace('base_url = "https://example.test/v1"', 'base_url = "x"\nstart = "nope"') + CLI_CHOICES
    with pytest.raises(ValueError, match=r"model\.start"):
        load_settings(write_config(tmp_path, text), env={})


def test_choice_with_unknown_backend_is_a_config_error_naming_it(tmp_path: Path) -> None:
    text = TOML + '\n[[model.choices]]\nid = "x"\nlabel = "X"\nbackend = "other"\n'
    with pytest.raises(ValueError, match="other"):
        load_settings(write_config(tmp_path, text), env={})


@pytest.mark.parametrize("key", ["big_saving_share", "big_saving_amount"])
@pytest.mark.parametrize("value", ['"abc"', '""', "-1", '"-0.01"', "true"])
def test_bad_pricing_value_is_a_config_error_naming_the_setting(
    tmp_path: Path, key: str, value: str
) -> None:
    path = write_config(tmp_path, TOML + f"\n[pricing]\n{key} = {value}\n")
    with pytest.raises(ValueError, match=f"pricing.{key}"):
        load_settings(path, env={})


@pytest.mark.parametrize("value", ['"0"', "0", '"0.01"', "0.5"])
def test_pricing_value_at_or_above_zero_is_accepted(tmp_path: Path, value: str) -> None:
    path = write_config(
        tmp_path, TOML + f"\n[pricing]\nbig_saving_share = {value}\nbig_saving_amount = {value}\n"
    )
    settings = load_settings(path, env={})
    assert settings.big_saving_share == Decimal(value.strip('"'))
    assert settings.big_saving_amount == Decimal(value.strip('"'))


@pytest.mark.parametrize("value", ['"1.01"', "15", '"15"', "1.01"])
def test_big_saving_share_above_one_is_a_config_error_naming_the_setting(
    tmp_path: Path, value: str
) -> None:
    path = write_config(tmp_path, TOML + f"\n[pricing]\nbig_saving_share = {value}\n")
    with pytest.raises(ValueError, match="pricing.big_saving_share"):
        load_settings(path, env={})


@pytest.mark.parametrize("value", ['"1"', "1", '"1.00"'])
def test_big_saving_share_of_exactly_one_is_accepted(tmp_path: Path, value: str) -> None:
    path = write_config(tmp_path, TOML + f"\n[pricing]\nbig_saving_share = {value}\n")
    assert load_settings(path, env={}).big_saving_share == Decimal("1")


def test_big_saving_amount_may_be_above_one(tmp_path: Path) -> None:
    path = write_config(tmp_path, TOML + '\n[pricing]\nbig_saving_amount = "75"\n')
    assert load_settings(path, env={}).big_saving_amount == Decimal("75")


def test_runner_up_margin_defaults_to_30_and_reads_the_file(tmp_path: Path) -> None:
    assert load_settings(write_config(tmp_path), env={}).runner_up_margin == Decimal("30")
    other = tmp_path / "o"
    other.mkdir()
    path = write_config(other, TOML + '\n[pricing]\nrunner_up_margin = "0"\n')
    assert load_settings(path, env={}).runner_up_margin == Decimal("0")


@pytest.mark.parametrize("value", ['"abc"', "-1", '"-0.01"'])
def test_bad_runner_up_margin_names_the_setting(tmp_path: Path, value: str) -> None:
    path = write_config(tmp_path, TOML + f"\n[pricing]\nrunner_up_margin = {value}\n")
    with pytest.raises(ValueError, match="pricing.runner_up_margin"):
        load_settings(path, env={})


def test_cache_settings_default_and_override(tmp_path: Path) -> None:
    defaults = load_settings(write_config(tmp_path), env={})
    assert (defaults.deal_fresh_hours, defaults.price_stale_days) == (24, 3)
    other = tmp_path / "other"
    other.mkdir()
    text = TOML + "\n[cache]\ndeal_fresh_hours = 6\nprice_stale_days = 0\n"
    settings = load_settings(write_config(other, text), env={})
    assert (settings.deal_fresh_hours, settings.price_stale_days) == (6, 0)


@pytest.mark.parametrize("key", ["deal_fresh_hours", "price_stale_days"])
@pytest.mark.parametrize("value", ["-1", "1.5", '"3"', "true"])
def test_bad_cache_value_is_a_config_error_naming_the_setting(
    tmp_path: Path, key: str, value: str
) -> None:
    path = write_config(tmp_path, TOML + f"\n[cache]\n{key} = {value}\n")
    with pytest.raises(ValueError, match=f"cache.{key}"):
        load_settings(path, env={})


def test_shipped_config_sets_the_cache_window() -> None:
    settings = load_settings(Path("config/shopperbuddy.toml"), env={})
    assert settings.deal_fresh_hours == 24 and settings.price_stale_days == 3


def test_discovery_default_metrics_are_read_per_category(tmp_path: Path) -> None:
    text = TOML + '\n[discovery.default_metrics]\nheadphones = ["comfort", "battery_h"]\n'
    settings = load_settings(write_config(tmp_path, text), env={})
    assert settings.default_metrics == {"headphones": ("comfort", "battery_h")}


def test_discovery_default_metrics_default_to_none_configured(tmp_path: Path) -> None:
    assert load_settings(write_config(tmp_path), env={}).default_metrics == {}


@pytest.mark.parametrize("value", ['"comfort"', "[]", "[1]", '["comfort", "comfort"]'])
def test_bad_default_metrics_is_a_config_error_naming_the_setting(
    tmp_path: Path, value: str
) -> None:
    path = write_config(tmp_path, TOML + f"\n[discovery.default_metrics]\nheadphones = {value}\n")
    with pytest.raises(ValueError, match=r"discovery\.default_metrics\.headphones"):
        load_settings(path, env={})


def test_shipped_config_defaults_name_real_metrics_of_each_category() -> None:
    from shopperbuddy.catalog import load_catalog

    settings = load_settings(Path("config/shopperbuddy.toml"), env={})
    catalog = load_catalog()
    assert set(settings.default_metrics) == set(catalog.categories)
    for category, ids in settings.default_metrics.items():
        known = cast("dict[str, object]", catalog.categories[category]["metrics"])
        assert set(ids) <= set(known)


def test_repr_and_str_of_settings_never_show_the_api_key(tmp_path: Path) -> None:
    settings = load_settings(write_config(tmp_path), env={"OPENROUTER_API_KEY": "sk-secret-value-123"})
    assert settings.model_api_key == "sk-secret-value-123"  # still usable by the model client
    assert "sk-secret-value-123" not in repr(settings)
    assert "sk-secret-value-123" not in str(settings)


def test_trends_default_when_table_absent(tmp_path: Path) -> None:
    t = load_settings(write_config(tmp_path), env={}).trends
    assert (t.min_saving_amount, t.min_saving_share) == (Decimal("10.00"), Decimal("0.05"))
    assert (t.weight_saving, t.weight_time, t.weight_featured) == (
        Decimal("0.60"), Decimal("0.25"), Decimal("0.15"),
    )
    assert (t.floor, t.max_cards, t.max_per_category) == (Decimal("0.30"), 6, 2)
    assert t.household_categories == ()


def test_trends_table_overrides_and_lists_household_categories(tmp_path: Path) -> None:
    text = TOML + '\n[trends]\nmax_cards = 3\nfloor = "0.5"\nhousehold_categories = ["food", "energy"]\n'
    t = load_settings(write_config(tmp_path, text), env={}).trends
    assert (t.max_cards, t.floor, t.household_categories) == (3, Decimal("0.5"), ("food", "energy"))


@pytest.mark.parametrize(
    ("line", "key"),
    [
        ('floor = "abc"', "floor"),
        ("floor = 1.5", "floor"),
        ("min_saving_amount = -1", "min_saving_amount"),
        ("max_cards = -1", "max_cards"),
        ("max_cards = true", "max_cards"),
        ("max_per_category = 1.5", "max_per_category"),
        ('household_categories = "food"', "household_categories"),
    ],
)
def test_bad_trends_value_names_the_setting(tmp_path: Path, line: str, key: str) -> None:
    path = write_config(tmp_path, TOML + f"\n[trends]\n{line}\n")
    with pytest.raises(ValueError, match=f"trends.{key}"):
        load_settings(path, env={})
