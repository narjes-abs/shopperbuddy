"""Model registry: the allow-list, the active model, and the checked switch (ADR 0004).

The active model lives in memory only; the config file sets the default at start.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace

from langchain_core.language_models import BaseChatModel

from shopperbuddy.catalog import Catalog
from shopperbuddy.chat_models import DemoChatModel, ModelKind, make_chat_model
from shopperbuddy.config import ModelChoice, Settings
from shopperbuddy.model_check import CheckResult, check_model

ModelFactory = Callable[..., BaseChatModel]  # (choice, max_retries=None)

SKIPPED_CHECK = CheckResult(True, True, True, 0, "ok")


class UnknownModel(KeyError):
    """The id is not on the allow-list."""


@dataclass(frozen=True)
class ActiveModel:
    id: str
    label: str
    backend: ModelKind


def default_factory(settings: Settings, catalog: Catalog) -> ModelFactory:
    """Builds the Demo model or an OpenRouter model for the choice's id.

    `max_retries` is 0 for the model the check probes, so a rate-limited model costs one call;
    the active model is built again with the client's default retries.
    """

    def build(choice: ModelChoice, max_retries: int | None = None) -> BaseChatModel:
        if choice.backend == "demo":
            return DemoChatModel(catalog=catalog)
        return make_chat_model(replace(settings, model_name=choice.id), catalog, max_retries=max_retries)[0]

    return build


class ModelRegistry:
    def __init__(
        self, settings: Settings, model: BaseChatModel, kind: ModelKind, factory: ModelFactory
    ) -> None:
        self._settings = settings
        self._factory = factory
        self._model = model
        self._active = self._describe_start(kind)

    def _describe_start(self, kind: ModelKind) -> ActiveModel:
        model_id = self._settings.model_name if kind == "openrouter" else "demo"
        fallback = self._settings.model_name if kind == "openrouter" else "Demo model"
        label = next((c.label for c in self._settings.model_choices if c.id == model_id), fallback)
        return ActiveModel(model_id, label, kind)

    def current(self) -> tuple[BaseChatModel, ModelKind]:
        """The model and kind a turn should use; read once at the start of the turn."""
        return self._model, self._active.backend

    def active(self) -> ActiveModel:
        return self._active

    def choices(self) -> tuple[ModelChoice, ...]:
        return self._settings.model_choices

    async def switch(self, choice_id: str) -> CheckResult:
        """Make the choice active if it passes the model check; else change nothing."""
        choice = next((c for c in self._settings.model_choices if c.id == choice_id), None)
        if choice is None:
            raise UnknownModel(choice_id)
        if choice.backend == "demo":  # no outside call, and it never calls `ping`
            result = SKIPPED_CHECK
            model = self._factory(choice)
        elif not self._settings.model_api_key:
            return CheckResult(False, False, False, 0, "no_key")
        else:
            probe = self._factory(choice, max_retries=0)
            result = await check_model(probe, self._settings.model_check_timeout_s)
            if result.ok:
                model = self._factory(choice)
        if result.ok:
            self._model = model
            self._active = ActiveModel(choice.id, choice.label, choice.backend)
        return result
