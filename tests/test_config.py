"""Settings loading: TOML file plus environment, parsed once."""

from __future__ import annotations

from decimal import Decimal
from pathlib import Path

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
