"""Chat models: the real one when a key exists, a Demo model otherwise."""

from __future__ import annotations

import json
import re
from collections.abc import AsyncIterator, Iterator, Sequence
from typing import Any, Literal

from langchain_core.callbacks import (
    AsyncCallbackManagerForLLMRun,
    CallbackManagerForLLMRun,
)
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, BaseMessage, SystemMessage, ToolMessage
from langchain_core.outputs import ChatGeneration, ChatGenerationChunk, ChatResult
from langchain_openai import ChatOpenAI
from pydantic import SecretStr

from shopperbuddy.catalog import Catalog
from shopperbuddy.config import Backend, Settings
from shopperbuddy.deals import parse_budget

Goal = Literal["deal", "discover", "profile", "advice", "unclear"]
ModelKind = Backend

REPLY_BY_CARD = {
    "deal": "Here is the lowest total cost I found in the sample catalog.",
    "question": "One thing first, so the total is right.",
    "unknown_metric": "I cannot judge by that. Keep at least one of the metrics from the last list.",
    "compare": "Here are the best fits from the sample catalog. Tap a card for details.",
    "offer": "Here is what I know about this offer.",
}
FAILED_REPLY = "I could not complete that step, so I will not guess. Please try again in a moment."
OFF_REPLY = "That step is switched off in this setup."
NONE_REPLY = "That is not in the sample catalog. Try a product like the Sony headphones."
OTHER_REPLY = (
    "I am the Demo model and know only the sample catalog. Try asking for the best price of "
    "the Sony headphones, or for headphones for flights under a budget."
)


# A general shopping question the Demo router answers with general advice (goal "advice").
GENERAL_QUESTION = re.compile(
    r"\b(?:what\s+(?:should|do)\s+i\s+look\s+for|what\s+to\s+look\s+for|how\s+(?:do\s+i\s+|to\s+)choose"
    r"|help\s+me\s+(?:choose|pick|find)|tips\s+for|what\s+matters)\b",
    re.I,
)


# Tool results that ride along with a card in the same round. They never count as the card shown.
NOTE_TYPES = frozenset({"saved"})


def tool_card(message: ToolMessage) -> dict[str, Any]:
    """The JSON object a tool result carries, or {} when it is not one."""
    try:
        card = json.loads(str(message.content))
    except ValueError:
        return {}
    return card if isinstance(card, dict) else {}


def _latest_card(messages: Sequence[BaseMessage]) -> dict[str, Any] | None:
    """The newest tool result that is not a note (see `NOTE_TYPES`)."""
    for m in reversed(messages):
        if isinstance(m, ToolMessage) and (card := tool_card(m)).get("type") not in NOTE_TYPES:
            return card
    return None


_ADD_WORDS = ("add ", "include ", "also ", " with ")
_DROP_WORDS = ("drop ", "without ", "ignore ", "skip ", "remove ", "forget ")
_PICK_WORDS = ("best one", "best fit", "first one", "top one", "that one", "this one", "top pick")


def _latest_compare(messages: Sequence[BaseMessage]) -> dict[str, Any] | None:
    """The newest list shown, looking past refusals (`unknown_metric`) and notes."""
    for m in reversed(messages[:-1]):
        if isinstance(m, ToolMessage) and (card := tool_card(m)).get("type") not in NOTE_TYPES | {"unknown_metric"}:
            return card if card.get("type") == "compare" else None
    return None


def _changed_metrics(
    text: str, messages: Sequence[BaseMessage], catalog: Catalog
) -> tuple[dict[str, Any], list[str]] | None:
    """The shopper adds or drops a metric of the last list: the card and the new metric list."""
    card = _latest_compare(messages)
    category = catalog.find_category(str(card["need"])) if card else None
    if card is None or category is None:
        return None
    lowered = f" {text.casefold()} "
    named = [
        label
        for label in (str(m["label"]) for m in catalog.categories[category]["metrics"].values())  # type: ignore[attr-defined]
        if label.casefold() in lowered
    ]
    current = [str(m) for m in card["metrics"]]
    if named and any(w in lowered for w in _DROP_WORDS):
        return card, [m for m in current if m not in named]
    if named and any(w in lowered for w in _ADD_WORDS):
        return card, [*current, *(n for n in named if n not in current)]
    return None


def _picked_product(text: str, messages: Sequence[BaseMessage]) -> str | None:
    """"The best one" after a list: the name of the best fit, no details repeated."""
    card = _latest_compare(messages)
    if card is None or not any(w in text.casefold() for w in _PICK_WORDS):
        return None
    best = next((i for i in card["items"] if i["best_fit"]), None)
    return None if best is None else str(best["product"]["name"])


ABOUT_PREFIX = "The shopper is asking about the catalog product "


def _about(messages: Sequence[BaseMessage]) -> str | None:
    """The product name the conversation is about, from the system line `build_graph` adds."""
    for m in messages:
        text = str(m.content)
        if isinstance(m, SystemMessage) and text.startswith(ABOUT_PREFIX):
            return text.removeprefix(ABOUT_PREFIX).removesuffix(".")
    return None


ABOUT_TREND_PREFIX = "The shopper is asking about the outside offer with id "


def _about_trend(messages: Sequence[BaseMessage]) -> str | None:
    """The offer id the conversation is about, from the system line `build_graph` adds."""
    for m in messages:
        text = str(m.content)
        if isinstance(m, SystemMessage) and text.startswith(ABOUT_TREND_PREFIX):
            return text.removeprefix(ABOUT_TREND_PREFIX).split(" ", 1)[0].removesuffix(".")
    return None


def _alternatives(text: str, catalog: Catalog) -> str | None:
    """"Alternatives" for a known product: the product's category name."""
    product = catalog.find_product(text)
    if product is None or "alternative" not in text.casefold():
        return None
    return product.category


_PRICE_ASK = re.compile(
    r"\b(?:best price|lowest price|price|cheapest|cost|deal)\b(?:\s+(?:for|of|on))?\s+(?:(?:an?|the)\s+)?(?P<what>[^?!.,;]+)",
    re.IGNORECASE,
)
_NOT_A_PRODUCT = frozenset({"it", "this", "that", "them", "these", "those", "one", "me", "now", "today"})


def _unknown_product(text: str, catalog: Catalog) -> str | None:
    """The name in a price ask for a product the catalog does not have ("best price for a Pixel 9").

    Only called once no catalog product or category matched the text. A pronoun is not a name.
    """
    if (match := _PRICE_ASK.search(text)) is None:
        return None
    name = match["what"].strip()
    return None if name.casefold() in _NOT_A_PRODUCT else name


def _followed_product(messages: Sequence[BaseMessage]) -> str | None:
    """A follow-up in a deal conversation: the product of the newest card shown, if it was a deal or offer."""
    card = _latest_card(messages)
    if card is None or card.get("type") not in {"deal", "offer"}:
        return None
    return str(card["product"]["name"])


def demo_step(messages: Sequence[BaseMessage], catalog: Catalog) -> AIMessage:
    """Deterministic routing for the Demo model (design 3). No LLM, no price text.

    A deal turn is four rounds of tools: get_product; get_cached_deal; get_offers, get_deals and
    get_shop_benefits together; compute_total_cost and save_deal together. A cache hit ends
    after the second round. With the router and the reply that is 10 steps at most.
    """
    last = messages[-1]
    made = sum(len(m.tool_calls) for m in messages if isinstance(m, AIMessage))

    def calls(*specs: tuple[str, dict[str, Any]]) -> AIMessage:
        return AIMessage(
            content="",
            tool_calls=[
                {"name": name, "args": args, "id": f"demo-{made + i + 1}"}
                for i, (name, args) in enumerate(specs)
            ],
        )

    if isinstance(last, ToolMessage):
        # One round's results: every tool message after the last assistant message.
        batch = []
        switched_off = False
        for m in reversed(messages):
            if not isinstance(m, ToolMessage):
                break
            switched_off = switched_off or m.status == "error"
            batch.append(tool_card(m))
        if any(c.get("type") == "tool_failed" for c in batch):
            return AIMessage(content=FAILED_REPLY)
        if switched_off:
            return AIMessage(content=OFF_REPLY)
        types = {str(c.get("type")) for c in batch}
        if types == {"product"}:
            return calls(("get_cached_deal", {"product_id": batch[0]["product"]["id"]}))
        if types == {"cache_miss"}:
            pid = {"product_id": batch[0]["product_id"]}
            return calls(("get_offers", pid), ("get_deals", pid), ("get_shop_benefits", pid))
        if {"offers", "deals", "benefits"} <= types:
            pid = {"product_id": next(c["product_id"] for c in batch if c["type"] == "offers")}
            return calls(("compute_total_cost", pid), ("save_deal", pid))
        card_type = next((t for t in ("deal", "question", "compare", "unknown_metric", "offer") if t in types), "none")
        return AIMessage(content=REPLY_BY_CARD.get(card_type, NONE_REPLY))

    text = str(last.content)

    if (offer_id := _about_trend(messages)) is not None:  # every message here is about that offer
        return calls(("get_trend", {"id": offer_id}))
    if (category := _alternatives(text, catalog)) is not None:  # before the named-product rule
        return calls(("search_products", {"need": category, "budget": None}))
    product = catalog.find_product(text)
    if product:
        return calls(("get_product", {"query": product.name}))
    if (picked := _picked_product(text, messages)) is not None:
        return calls(("get_product", {"query": picked}))
    if (changed := _changed_metrics(text, messages, catalog)) is not None:
        last_list, names = changed
        args = {"need": last_list["need"], "budget": last_list["budget"], "metrics": names}
        return calls(("search_products", args))
    # A category goes before the open-question rule, so a shopper who asks for something
    # else is not sent back to the same question (review R3).
    if catalog.find_category(text):
        budget = parse_budget(text)
        return calls(("search_products", {"need": text, "budget": None if budget is None else str(budget)}))
    if (unknown := _unknown_product(text, catalog)) is not None:
        return calls(("get_product", {"query": unknown}))  # the tool answers "not in the sample catalog"
    card = _latest_card(messages)
    if card is not None:
        if card.get("type") == "question":
            pid = {"product_id": card["product"]["id"]}
            return calls(("compute_total_cost", pid), ("save_deal", pid))
    if (followed := _followed_product(messages)) is not None:  # "any cheaper?": same product again
        return calls(("get_product", {"query": followed}))
    if (about := _about(messages)) is not None:  # no product or category named: ask about this one
        return calls(("get_product", {"query": about}))
    return AIMessage(content=OTHER_REPLY)


def demo_route(messages: Sequence[BaseMessage], catalog: Catalog, about: str | None = None) -> Goal:
    """The Demo model's router: the same keyword rules as `demo_step`, giving a goal."""
    text = str(messages[-1].content)
    if _alternatives(text, catalog) is not None:
        return "discover"
    if catalog.find_product(text) or _picked_product(text, messages) is not None:
        return "deal"
    if _changed_metrics(text, messages, catalog) is not None or catalog.find_category(text):
        return "discover"
    if GENERAL_QUESTION.search(text) and about is None:
        return "advice"  # before the follow-up rules: a general question mid-search gets advice
    if _unknown_product(text, catalog) is not None:
        return "deal"  # a named product the catalog lacks: the deal tools say so
    latest = _latest_card(messages)
    if latest is not None and latest.get("type") == "question":
        return "deal"  # the shopper answered the benefits question
    if _followed_product(messages) is not None:
        return "deal"  # a follow-up after a deal or offer card
    return "deal" if about is not None else "unclear"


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


def make_chat_model(
    settings: Settings, catalog: Catalog, max_retries: int | None = None
) -> tuple[BaseChatModel, ModelKind]:
    """OpenRouter chat model when a key is set, else the Demo model.

    `max_retries` goes to the client (None keeps its default); the model check passes 0.
    """
    if settings.model_api_key:
        model = ChatOpenAI(
            model=settings.model_name,
            base_url=settings.model_base_url,
            api_key=SecretStr(settings.model_api_key),
            streaming=True,
            max_retries=max_retries,
        )
        return model, "openrouter"
    return DemoChatModel(catalog=catalog), "demo"
