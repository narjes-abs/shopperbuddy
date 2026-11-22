"""Settings: parsed once from the TOML file plus the environment."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass
from decimal import Decimal
from pathlib import Path
from typing import Any

from dotenv import load_dotenv

# Relative to the working directory (the repo root for scripts/dev.sh and scripts/servers.sh).
DEFAULT_CONFIG = Path("config") / "shopperbuddy.toml"


@dataclass(frozen=True)
class Settings:
    """Everything the app reads from config and environment.

    `model_api_key` comes only from the environment (`OPENROUTER_API_KEY`),
    never from the file. None means no key: the Demo model is used.
    """

    model_name: str
    model_base_url: str
    system_prompt: str
    iteration_limit: int
    threads_path: Path
    app_path: Path
    model_api_key: str | None
    big_saving_share: Decimal = Decimal("0.15")
    big_saving_amount: Decimal = Decimal("50")


def _require(table: Mapping[str, Any], section: str, key: str) -> Any:
    section_table = table.get(section, {})
    if key not in section_table:
        raise ValueError(f"missing setting {section}.{key} in the config file")
    return section_table[key]


def load_settings(path: Path | None = None, env: Mapping[str, str] | None = None) -> Settings:
    """Read the config file and the key from the environment.

    `path` defaults to `SHOPPERBUDDY_CONFIG` or `config/shopperbuddy.toml` in the
    working directory. When `env` is None, `.env` in the working directory is loaded
    and the real environment is used. Relative `paths.*` resolve against the config
    file's own folder.
    """
    if env is None:
        load_dotenv(Path.cwd() / ".env")
        env = os.environ
    if path is None:
        configured = env.get("SHOPPERBUDDY_CONFIG")
        path = Path(configured) if configured else DEFAULT_CONFIG
    base = path.resolve().parent
    with path.open("rb") as handle:
        table = tomllib.load(handle)
    threads = Path(str(_require(table, "paths", "threads")))
    if not threads.is_absolute():
        threads = base / threads
    app = Path(str(table["paths"].get("app", "data/app.sqlite")))
    if not app.is_absolute():
        app = base / app
    pricing = table.get("pricing", {})
    return Settings(
        model_name=str(_require(table, "model", "name")),
        model_base_url=str(_require(table, "model", "base_url")),
        system_prompt=str(_require(table, "agent", "system_prompt")),
        iteration_limit=int(_require(table, "agent", "iteration_limit")),
        threads_path=threads,
        app_path=app,
        model_api_key=env.get("OPENROUTER_API_KEY") or None,
        big_saving_share=Decimal(str(pricing.get("big_saving_share", "0.15"))),
        big_saving_amount=Decimal(str(pricing.get("big_saving_amount", "50"))),
    )
