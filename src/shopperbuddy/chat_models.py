"""Chat models: the real one when a key exists, a Demo model otherwise."""

from __future__ import annotations

from collections.abc import AsyncIterator, Iterator
from typing import Any, Literal

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from shopperbuddy.config import Settings

ModelKind = Literal["demo", "openrouter"]

DEMO_REPLY = (
    "Hi, I am the Demo model. Real answers need a model key in the .env file. "
    "Meanwhile, what are you looking for?"
)


def _demo_words() -> list[str]:
    words = DEMO_REPLY.split(" ")
    return [w + " " for w in words[:-1]] + [words[-1]]


class DemoChatModel(BaseChatModel):
    """Used when no model key is set: streams a fixed reply word by word.

    It never names a product or a price.
    """

    @property
    def _llm_type(self) -> str:
        return "shopperbuddy-demo"

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=DEMO_REPLY))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        for word in _demo_words():
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        for word in _demo_words():
            yield ChatGenerationChunk(message=AIMessageChunk(content=word))


def make_chat_model(settings: Settings) -> tuple[BaseChatModel, ModelKind]:
    """OpenRouter chat model when a key is set, else the Demo model."""
    if settings.model_api_key:
        model = ChatOpenAI(
            model=settings.model_name,
            base_url=settings.model_base_url,
            api_key=SecretStr(settings.model_api_key),
            streaming=True,
        )
        return model, "openrouter"
    return DemoChatModel(), "demo"
