"""Settings: parsed once from the TOML file plus the environment."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv

# Relative to the working directory (the repo root for scripts/dev.sh and scripts/servers.sh).
DEFAULT_CONFIG = Path("config") / "shopperbuddy.toml"


Backend = Literal["demo", "openrouter"]
BACKENDS: tuple[str, ...] = ("demo", "openrouter")


@dataclass(frozen=True)
class ModelChoice:
    """One model the developer allows (`[[model.choices]]`)."""

    id: str
    label: str
    backend: Backend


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
    model_api_key: str | None = field(repr=False)  # a secret: never in repr or logs
    big_saving_share: Decimal = Decimal("0.15")
    big_saving_amount: Decimal = Decimal("50")
    runner_up_margin: Decimal = Decimal("30")
    model_check_timeout_s: float = 15.0
    model_choices: tuple[ModelChoice, ...] = ()
    developer_panel: bool = False
    deal_fresh_hours: int = 24
    price_stale_days: int = 3
    # Metric ids Discovery judges a category by when the need names none (see `[discovery]`).
    default_metrics: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    tools_enabled: Mapping[str, bool] = field(default_factory=dict)


def _default_metrics(table: Mapping[str, Any]) -> dict[str, tuple[str, ...]]:
    result: dict[str, tuple[str, ...]] = {}
    for category, ids in table.items():
        setting = f"[discovery.default_metrics] {category} (discovery.default_metrics.{category})"
        if (
            not isinstance(ids, list)
            or not ids
            or not all(isinstance(i, str) for i in ids)
            or len(set(ids)) != len(ids)
        ):
            raise ValueError(f"{setting} must be a list of distinct metric ids")
        result[category] = tuple(ids)
    return result


def _tool_flags(table: Mapping[str, Any]) -> dict[str, bool]:
    for name, flag in table.items():
        if not isinstance(flag, bool):
            raise ValueError(f"[tools] {name} (tools.{name}) must be true or false")
    return dict(table)


def _require(table: Mapping[str, Any], section: str, key: str) -> Any:
    section_table = table.get(section, {})
    if key not in section_table:
        raise ValueError(f"missing setting {section}.{key} in the config file")
    return section_table[key]


def _check_timeout(value: Any) -> float:
    if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
        raise ValueError("[model] check_timeout_s must be a number above 0")
    return float(value)


def _pricing_number(
    pricing: Mapping[str, Any], key: str, default: str, maximum: Decimal | None = None
) -> Decimal:
    value = pricing.get(key, default)
    bounds = "0 or more" if maximum is None else f"from 0 to {maximum} (0.15 means 15 %)"
    message = f"[pricing] {key} (pricing.{key}) must be a number {bounds}"
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise ValueError(message)
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(message) from None
    if not number.is_finite() or number < 0 or (maximum is not None and number > maximum):
        raise ValueError(message)
    return number


def _cache_count(cache: Mapping[str, Any], key: str, default: int) -> int:
    value = cache.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"[cache] {key} (cache.{key}) must be a whole number, 0 or more")
    return value


def _choices(raw: Any) -> tuple[ModelChoice, ...]:
    choices = []
    for entry in raw or []:
        for key in ("id", "label", "backend"):
            if key not in entry:
                raise ValueError(f"[[model.choices]] entry is missing {key}")
        if entry["backend"] not in BACKENDS:
            raise ValueError(
                f"[[model.choices]] {entry['id']}: backend {entry['backend']!r} "
                f"must be one of {', '.join(BACKENDS)}"
            )
        choices.append(ModelChoice(str(entry["id"]), str(entry["label"]), entry["backend"]))
    return tuple(choices)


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
        big_saving_share=_pricing_number(pricing, "big_saving_share", "0.15", Decimal(1)),
        big_saving_amount=_pricing_number(pricing, "big_saving_amount", "50"),
        runner_up_margin=_pricing_number(pricing, "runner_up_margin", "30"),
        model_check_timeout_s=_check_timeout(table["model"].get("check_timeout_s", 15)),
        model_choices=_choices(table["model"].get("choices")),
        developer_panel=bool(table.get("developer", {}).get("panel", False)),
        deal_fresh_hours=_cache_count(table.get("cache", {}), "deal_fresh_hours", 24),
        price_stale_days=_cache_count(table.get("cache", {}), "price_stale_days", 3),
        tools_enabled=_tool_flags(table.get("tools", {})),
        default_metrics=_default_metrics(table.get("discovery", {}).get("default_metrics", {})),
    )
