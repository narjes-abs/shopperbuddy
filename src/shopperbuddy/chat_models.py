"""Chat models: the real one when a key exists, a Demo model otherwise."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, Literal

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from shopperbuddy.catalog import Catalog
from shopperbuddy.config import Settings
from shopperbuddy.deals import parse_budget

ModelKind = Literal["demo", "openrouter"]

REPLY_BY_CARD = {
    "deal": "Here is the lowest total cost I found in the sample catalog.",
    "question": "One thing first, so the total is right.",
    "compare": "Here are the best fits from the sample catalog. Tap a card for details.",
}
NONE_REPLY = "I could not find that in the sample catalog. Try a product like the Sony headphones."
OTHER_REPLY = (
    "I am the Demo model and know only the sample catalog. Try asking for the best price of "
    "the Sony headphones, or for headphones for flights under a budget."
)


def _card(message: ToolMessage) -> dict[str, Any]:
    try:
        card = json.loads(str(message.content))
    except ValueError:
        return {}
    return card if isinstance(card, dict) else {}


def demo_step(messages: Sequence[BaseMessage], catalog: Catalog) -> AIMessage:
    """Deterministic routing for the Demo model (design 3). No LLM, no price text."""
    last = messages[-1]
    if isinstance(last, ToolMessage):
        return AIMessage(content=REPLY_BY_CARD.get(str(_card(last).get("type")), NONE_REPLY))

    text = str(last.content)
    call_id = f"demo-{sum(len(m.tool_calls) for m in messages if isinstance(m, AIMessage)) + 1}"

    def call(name: str, args: dict[str, Any]) -> AIMessage:
        return AIMessage(content="", tool_calls=[{"name": name, "args": args, "id": call_id}])

    product = catalog.find_product(text)
    if product:
        return call("deal_search", {"product": product.name})
    # A category goes before the open-question rule, so a shopper who asks for something
    # else is not sent back to the same question (review R3).
    if catalog.find_category(text):
        budget = parse_budget(text)
        return call("discover", {"need": text, "budget": None if budget is None else str(budget)})
    latest = next((m for m in reversed(messages) if isinstance(m, ToolMessage)), None)
    if latest is not None:
        card = _card(latest)
        if card.get("type") == "question":
            return call("deal_search", {"product": card["product"]["name"]})
    return AIMessage(content=OTHER_REPLY)


def _chunks(message: AIMessage) -> list[ChatGenerationChunk]:
    """A text reply streams word by word; a tool call goes out as one chunk."""
    if message.tool_calls:
        calls = [
            {"name": c["name"], "args": json.dumps(c["args"]), "id": c["id"], "index": i}
            for i, c in enumerate(message.tool_calls)
        ]
        chunk = AIMessageChunk(content="", tool_call_chunks=calls)  # type: ignore[arg-type]
        return [ChatGenerationChunk(message=chunk)]
    words = str(message.content).split(" ")
    return [
        ChatGenerationChunk(message=AIMessageChunk(content=w))
        for w in [w + " " for w in words[:-1]] + [words[-1]]
    ]


class DemoChatModel(BaseChatModel):
    """Used when no model key is set: routes by `demo_step`, never invents a product or price."""

    catalog: Catalog

    @property
    def _llm_type(self) -> str:
        return "shopperbuddy-demo"

    def bind_tools(self, tools: Any, **kwargs: Any) -> DemoChatModel:
        return self  # the Demo model always knows its tools

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        return ChatResult(generations=[ChatGeneration(message=demo_step(messages, self.catalog))])

    def _stream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> Iterator[ChatGenerationChunk]:
        yield from _chunks(demo_step(messages, self.catalog))

    async def _astream(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: AsyncCallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> AsyncIterator[ChatGenerationChunk]:
        for chunk in _chunks(demo_step(messages, self.catalog)):
            yield chunk


def make_chat_model(settings: Settings, catalog: Catalog) -> tuple[BaseChatModel, ModelKind]:
    """OpenRouter chat model when a key is set, else the Demo model."""
    if settings.model_api_key:
        model = ChatOpenAI(
            model=settings.model_name,
            base_url=settings.model_base_url,
            api_key=SecretStr(settings.model_api_key),
            streaming=True,
        )
        return model, "openrouter"
    return DemoChatModel(catalog=catalog), "demo"
