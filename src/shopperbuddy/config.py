"""Settings: parsed once from the TOML file plus the environment."""

from __future__ import annotations

import os
import re
import tomllib
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any, Literal

from dotenv import load_dotenv

from shopperbuddy.budget import TurnBudget

# Relative to the working directory (the repo root for scripts/dev.sh and scripts/servers.sh).
DEFAULT_CONFIG = Path("config") / "shopperbuddy.toml"


Backend = Literal["demo", "openrouter", "claude_cli"]
BACKENDS: tuple[str, ...] = ("demo", "openrouter", "claude_cli")


@dataclass(frozen=True)
class ModelChoice:
    """One model the developer allows (`[[model.choices]]`)."""

    id: str
    label: str
    backend: Backend


@dataclass(frozen=True)
class TrendSource:
    """One `[[trends.sources]]` entry. `terms_ok` and `images_ok` are the owner's choice and
    stay false until set."""

    id: str
    kind: str  # "feed" or "page"; a snapshot source also one of SNAPSHOT_KINDS (the page format it is parsed as)
    url: str
    country: str
    trust: Decimal
    terms_ok: bool = False
    images_ok: bool = False
    link_hosts: tuple[str, ...] = ()
    # The owner's switch to fetch paths this site's robots.txt disallows (default false).
    ignore_robots: bool = False
    # What the source gives: "price" (offers for products) or "cashback" (a rate per shop).
    role: str = "price"
    # For a url with `{page}`: the pages to read, one request each.
    pages: tuple[str, ...] = ()


@dataclass(frozen=True)
class TrendSettings:
    """The trend picker's numbers (`[trends]`); every field has a default in code."""

    min_saving_amount: Decimal = Decimal("10.00")
    min_saving_share: Decimal = Decimal("0.05")
    weight_saving: Decimal = Decimal("0.60")
    weight_time: Decimal = Decimal("0.25")
    weight_featured: Decimal = Decimal("0.15")
    floor: Decimal = Decimal("0.30")
    max_cards: int = 6
    max_per_category: int = 2
    household_categories: tuple[str, ...] = ()
    refresh: str = "off"  # "background", "manual" or "off"
    refresh_hours: int = 8
    refresh_timeout_s: float = 120.0
    keep_per_set: int = 24
    user_agent: str = "ShopperBuddy/0.1 (+https://example.com/shopperbuddy)"
    min_interval_s: float = 2.0
    timeout_s: float = 10.0
    max_body_bytes: int = 1048576
    max_fetches_per_run: int = 60
    body_ttl_hours: int = 6  # a feed or page body is reused this long (UX 17b)
    robots_ttl_hours: int = 24
    failures_per_run: int = 3  # failed fetches from one source that skip it for the rest of the run
    failed_runs_to_pause: int = 3  # failed runs in a row that pause a source
    sources: tuple[TrendSource, ...] = ()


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
    model_start: str | None = None  # `[model] start`: the id of the choice to start with
    developer_panel: bool = False
    deal_fresh_hours: int = 24
    price_stale_days: int = 3
    max_message_chars: int = 500  # `[chat] max_message_chars`: the longest message the API takes
    # Metric ids Discovery judges a category by when the need names none (see `[discovery]`).
    default_metrics: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    tools_enabled: Mapping[str, bool] = field(default_factory=dict)
    trends: TrendSettings = field(default_factory=TrendSettings)
    budget: TurnBudget = field(default_factory=TurnBudget)
    # `[paths] snapshot`: the offer snapshot the catalog reads instead of the sample's offers.
    snapshot_path: Path | None = None
    # `[[snapshot.sources]]`: the feeds and search pages the snapshot tool reads (fetched with the
    # trend fetch rules) and `[snapshot]`: the fetch budget of one snapshot run.
    snapshot_sources: tuple[TrendSource, ...] = ()
    snapshot_budget: SnapshotBudget = field(default_factory=lambda: SnapshotBudget())
    # `[open_catalog]`: look a product the catalog lacks up in the `check24_compare` snapshot source.
    # Off by default, so tests never reach the network.
    open_catalog: bool = False
    lookup_fresh_hours: int = 24

    @property
    def start_choice(self) -> ModelChoice | None:
        return next((c for c in self.model_choices if c.id == self.model_start), None)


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


@dataclass(frozen=True)
class SnapshotBudget:
    """The fetch budget of one snapshot run (`[snapshot]`). A run stops cleanly at the first one hit."""

    min_interval_s: float = 3.0  # between two requests to one host; one request at a time
    max_requests_per_source: int = 20
    max_products: int = 10
    max_pages_per_product: int = 2  # search queries per product and search source
    max_body_bytes: int = 1048576
    run_timeout_s: float = 180.0


def _snapshot_budget(table: Mapping[str, Any]) -> SnapshotBudget:
    defaults = SnapshotBudget()
    values: dict[str, Any] = {}
    for key, default in vars(defaults).items():
        value = table.get(key, default)
        if isinstance(value, bool) or not isinstance(value, int | float) or value <= 0:
            raise ValueError(f"[snapshot] {key} (snapshot.{key}) must be a number above 0")
        if isinstance(default, int) and not isinstance(value, int):
            raise ValueError(f"[snapshot] {key} (snapshot.{key}) must be a whole number")
        values[key] = type(default)(value)
    if values["min_interval_s"] < 3:
        raise ValueError("[snapshot] min_interval_s (snapshot.min_interval_s) must be at least 3")
    return SnapshotBudget(**values)


# Snapshot source kinds and the role each serves. `{query}` kinds are fetched once per product query.
SNAPSHOT_KINDS = {
    "feed": "price", "pepper_search": "price", "check24_compare": "price",
    "topcashback_rates": "cashback", "payback_rates": "cashback",
}
QUERY_KINDS = ("pepper_search", "check24_compare")

_SOURCE_ID = re.compile(r"[A-Za-z0-9_-]{1,80}")  # live:{id}:{10 hex} must fit the 96-character card id


def _sources(
    raw: Any, table: str = "trends.sources", kinds: tuple[str, ...] = ("feed", "page")
) -> tuple[TrendSource, ...]:
    if not isinstance(raw, list):
        raise ValueError(f"[[{table}]] ({table}) must be a list of tables")
    found: list[TrendSource] = []
    for entry in raw:
        name = f"[[{table}]] ({table}) {entry.get('id', '?') if isinstance(entry, dict) else '?'}"
        if not isinstance(entry, dict):
            raise ValueError(f"{name} must be a table")
        for key in ("id", "url", "country", "trust"):
            if key not in entry:
                raise ValueError(f"{name} is missing {key}")
        if not isinstance(entry["id"], str) or not _SOURCE_ID.fullmatch(entry["id"]):
            raise ValueError(f"{name}: id must be 1 to 80 letters, digits, - or _")  # it is part of a card id
        if entry.get("kind") not in kinds:
            raise ValueError(f"{name}: kind must be one of {', '.join(repr(k) for k in kinds)}")
        if entry.get("kind") in QUERY_KINDS and "{query}" not in str(entry["url"]):
            raise ValueError(f"{name}: a search url must contain {{query}}")
        pages = entry.get("pages", [])
        if not isinstance(pages, list) or not all(isinstance(p, str) for p in pages):
            raise ValueError(f"{name}: pages must be a list of text")
        if ("{page}" in str(entry["url"])) != bool(pages):
            raise ValueError(f"{name}: a url with {{page}} needs pages, and pages need {{page}} in the url")
        role = entry.get("role", SNAPSHOT_KINDS.get(entry["kind"], "price"))
        if role != SNAPSHOT_KINDS.get(entry["kind"], "price"):
            raise ValueError(f"{name}: role must be {SNAPSHOT_KINDS.get(entry['kind'], 'price')!r} for kind {entry['kind']!r}")
        for flag in ("terms_ok", "images_ok", "ignore_robots"):
            if not isinstance(entry.get(flag, False), bool):
                raise ValueError(f"{name}: {flag} must be true or false")
        hosts = entry.get("link_hosts", [])
        if not isinstance(hosts, list) or not all(isinstance(h, str) for h in hosts):
            raise ValueError(f"{name}: link_hosts must be a list of text")
        try:
            trust = Decimal(str(entry["trust"]))
        except InvalidOperation:
            raise ValueError(f"{name}: trust must be a number from 0 to 1") from None
        if not trust.is_finite() or not 0 <= trust <= 1:
            raise ValueError(f"{name}: trust must be a number from 0 to 1")
        found.append(TrendSource(
            str(entry["id"]), entry["kind"], str(entry["url"]), str(entry["country"]), trust,
            entry.get("terms_ok", False), entry.get("images_ok", False), tuple(hosts),
            entry.get("ignore_robots", False), role, tuple(pages),
        ))
    return tuple(found)


def _trends(table: Mapping[str, Any]) -> TrendSettings:
    defaults = TrendSettings()

    def number(key: str, maximum: Decimal | None = None) -> Decimal:
        value = table.get(key, getattr(defaults, key))
        message = f"[trends] {key} (trends.{key}) must be a number from 0" + (
            f" to {maximum}" if maximum is not None else ""
        )
        if isinstance(value, bool) or not isinstance(value, str | int | float | Decimal):
            raise ValueError(message)
        try:
            result = Decimal(str(value))
        except InvalidOperation:
            raise ValueError(message) from None
        if not result.is_finite() or result < 0 or (maximum is not None and result > maximum):
            raise ValueError(message)
        return result

    def count(key: str) -> int:
        value = table.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"[trends] {key} (trends.{key}) must be a whole number, 0 or more")
        return value

    categories = table.get("household_categories", [])
    if not isinstance(categories, list) or not all(isinstance(c, str) for c in categories):
        raise ValueError("[trends] household_categories (trends.household_categories) must be a list of text")
    one = Decimal(1)
    mode = table.get("refresh", defaults.refresh)
    if mode not in ("background", "manual", "off"):
        raise ValueError('[trends] refresh (trends.refresh) must be "background", "manual" or "off"')
    hours = table.get("refresh_hours", defaults.refresh_hours)
    if isinstance(hours, bool) or not isinstance(hours, int) or not 6 <= hours <= 12:
        raise ValueError("[trends] refresh_hours (trends.refresh_hours) must be a whole number from 6 to 12")
    return TrendSettings(
        refresh=mode,
        refresh_hours=hours,
        refresh_timeout_s=float(number("refresh_timeout_s")),
        keep_per_set=count("keep_per_set"),
        user_agent=str(table.get("user_agent", defaults.user_agent)),
        min_interval_s=float(number("min_interval_s")),
        timeout_s=float(number("timeout_s")),
        max_body_bytes=count("max_body_bytes"),
        max_fetches_per_run=count("max_fetches_per_run"),
        body_ttl_hours=count("body_ttl_hours"),
        robots_ttl_hours=count("robots_ttl_hours"),
        failures_per_run=count("failures_per_run"),
        failed_runs_to_pause=count("failed_runs_to_pause"),
        sources=_sources(table.get("sources", [])),
        min_saving_amount=number("min_saving_amount"),
        min_saving_share=number("min_saving_share", one),
        weight_saving=number("weight_saving"),
        weight_time=number("weight_time"),
        weight_featured=number("weight_featured"),
        floor=number("floor", one),
        max_cards=count("max_cards"),
        max_per_category=count("max_per_category"),
        household_categories=tuple(categories),
    )


def _open_catalog_hours(table: Mapping[str, Any]) -> int:
    value = table.get("fresh_hours", 24)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("[open_catalog] fresh_hours (open_catalog.fresh_hours) must be a whole number, 0 or more")
    return value


def _cache_count(cache: Mapping[str, Any], key: str, default: int) -> int:
    value = cache.get(key, default)
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"[cache] {key} (cache.{key}) must be a whole number, 0 or more")
    return value


def _max_message_chars(chat: Mapping[str, Any]) -> int:
    value = chat.get("max_message_chars", 500)
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("[chat] max_message_chars (chat.max_message_chars) must be a whole number, 1 or more")
    return value


def _budget(table: Mapping[str, Any]) -> TurnBudget:
    defaults = TurnBudget()
    unknown = set(table) - set(TurnBudget.__dataclass_fields__)
    if unknown:
        raise ValueError(f"[budget] has unknown keys: {', '.join(sorted(unknown))}")
    values: dict[str, Any] = {}
    for key in TurnBudget.__dataclass_fields__:
        value = table.get(key, getattr(defaults, key))
        if isinstance(value, bool) or not isinstance(value, int | float) or value < 1:
            raise ValueError(f"[budget] {key} (budget.{key}) must be a number, 1 or more")
        if key != "turn_timeout_s" and not isinstance(value, int):
            raise ValueError(f"[budget] {key} (budget.{key}) must be a whole number")
        values[key] = float(value) if key == "turn_timeout_s" else value
    return TurnBudget(**values)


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


def _start(model: Mapping[str, Any], choices: tuple[ModelChoice, ...]) -> str | None:
    start = model.get("start")
    if start is not None and start not in {c.id for c in choices}:
        raise ValueError("[model] start (model.start) must be the id of one of the [[model.choices]]")
    return None if start is None else str(start)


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
    snapshot = table["paths"].get("snapshot")
    snapshot_path = None if snapshot is None else Path(str(snapshot))
    if snapshot_path is not None and not snapshot_path.is_absolute():
        snapshot_path = base / snapshot_path
    pricing = table.get("pricing", {})
    choices = _choices(table["model"].get("choices"))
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
        model_choices=choices,
        model_start=_start(table["model"], choices),
        developer_panel=bool(table.get("developer", {}).get("panel", False)),
        deal_fresh_hours=_cache_count(table.get("cache", {}), "deal_fresh_hours", 24),
        price_stale_days=_cache_count(table.get("cache", {}), "price_stale_days", 3),
        max_message_chars=_max_message_chars(table.get("chat", {})),
        tools_enabled=_tool_flags(table.get("tools", {})),
        trends=_trends(table.get("trends", {})),
        budget=_budget(table.get("budget", {})),
        default_metrics=_default_metrics(table.get("discovery", {}).get("default_metrics", {})),
        snapshot_path=snapshot_path,
        snapshot_sources=_sources(
            table.get("snapshot", {}).get("sources", []), "snapshot.sources", tuple(SNAPSHOT_KINDS)
        ),
        open_catalog=bool(table.get("open_catalog", {}).get("enabled", False)),
        lookup_fresh_hours=_open_catalog_hours(table.get("open_catalog", {})),
        snapshot_budget=_snapshot_budget({k: v for k, v in table.get("snapshot", {}).items() if k != "sources"}),
    )
