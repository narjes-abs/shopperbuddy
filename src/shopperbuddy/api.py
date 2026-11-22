"""HTTP API: streams assistant replies as Server-Sent Events (ADR 0001, ADR 0003)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import date
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Path, Request
from fastapi.responses import StreamingResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from shopperbuddy.agent import build_graph
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import ModelKind, make_chat_model
from shopperbuddy.config import Settings, load_settings
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.profile import MAX_LEVEL, MIN_LEVEL, Profile, ProfileStore
from shopperbuddy.tools import make_tools

logger = logging.getLogger(__name__)

ERROR_MESSAGE = "The assistant could not answer. Please try again."

ConversationId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class MessageIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class HistoryItem(BaseModel):
    role: Literal["shopper", "assistant"]
    text: str
    card: dict[str, Any] | None = None


class BenefitOut(BaseModel):
    id: str
    name: str
    shop: str | None


class ProfileOut(BaseModel):
    assumption_level: int
    held_benefit_ids: list[str]
    benefits_answered: bool
    available_benefits: list[BenefitOut]
    country: str
    currency: str


def known_benefit_ids() -> frozenset[str]:
    return frozenset(b.id for b in load_catalog().shop_benefits)


class ProfileIn(BaseModel):
    """Any subset of the settings; unknown fields and unknown benefit ids are rejected (422)."""

    model_config = ConfigDict(extra="forbid")
    assumption_level: Annotated[int, Field(ge=MIN_LEVEL, le=MAX_LEVEL, strict=True)] | None = None
    held_benefit_ids: list[str] | None = None
    benefits_answered: bool | None = None

    @field_validator("held_benefit_ids")
    @classmethod
    def known_ids(cls, ids: list[str] | None) -> list[str] | None:
        unknown = sorted(set(ids or []) - known_benefit_ids())
        if unknown:
            raise ValueError(f"unknown benefit ids: {unknown}")
        return None if ids is None else list(dict.fromkeys(ids))


CARD_TYPES = {"deal", "question", "compare"}
# Streamed as `result` events; `none` is never a history card.
STREAM_TYPES = CARD_TYPES | {"none"}


def card_of(message: object, types: set[str] = CARD_TYPES) -> dict[str, Any] | None:
    """The card a tool result carries, or None (non-JSON or a type not in `types`)."""
    if not isinstance(message, ToolMessage) or not isinstance(message.content, str):
        return None
    try:
        data = json.loads(message.content)
    except ValueError:
        return None
    if isinstance(data, dict) and data.get("type") in types:
        return data
    return None


class HistoryOut(BaseModel):
    conversation_id: str
    messages: list[HistoryItem]


class HealthOut(BaseModel):
    status: Literal["ok"]
    model: ModelKind


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def create_app(
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
    model_kind: ModelKind | None = None,
) -> FastAPI:
    """Build the app. With no model given, `make_chat_model(settings)` picks one."""
    settings = settings or load_settings()
    catalog = load_catalog()
    if model is None:
        model, model_kind = make_chat_model(settings, catalog)
    kind: ModelKind = model_kind or "demo"
    chat_model = model
    profile_store = ProfileStore(settings.app_path)

    def profile_out(profile: Profile) -> ProfileOut:
        return ProfileOut(
            assumption_level=profile.assumption_level,
            held_benefit_ids=list(profile.held_benefit_ids),
            benefits_answered=profile.benefits_answered,
            available_benefits=[
                BenefitOut(id=b.id, name=b.name, shop=b.shop) for b in catalog.shop_benefits
            ],
            country=catalog.country,
            currency=catalog.currency,
        )

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.threads_path.parent.mkdir(parents=True, exist_ok=True)
        thresholds = SavingThresholds(settings.big_saving_share, settings.big_saving_amount)
        tools = make_tools(catalog, profile_store, date.today, thresholds)
        async with AsyncSqliteSaver.from_conn_string(str(settings.threads_path)) as saver:
            app.state.graph = build_graph(chat_model, saver, settings.system_prompt, tools)
            yield

    app = FastAPI(lifespan=lifespan)

    @app.post("/conversations/{conversation_id}/messages")
    async def send_message(
        conversation_id: ConversationId, body: MessageIn, request: Request
    ) -> StreamingResponse:
        graph = request.app.state.graph
        config: RunnableConfig = {
            "configurable": {"thread_id": conversation_id},
            "recursion_limit": settings.iteration_limit,
        }

        async def events() -> AsyncIterator[str]:
            searching_sent = False
            try:
                async for chunk, meta in graph.astream(
                    {"messages": [HumanMessage(body.text)]}, config, stream_mode="messages"
                ):
                    if meta.get("langgraph_node") == "tools":
                        if (card := card_of(chunk, STREAM_TYPES)) is not None:
                            yield sse("result", card)
                    elif (
                        meta.get("langgraph_node") == "assistant"
                        and isinstance(chunk, AIMessageChunk)
                        and isinstance(chunk.content, str)
                        and chunk.content
                    ):
                        yield sse("token", {"text": chunk.content})
                    if (
                        not searching_sent
                        and meta.get("langgraph_node") == "assistant"
                        and isinstance(chunk, AIMessage)  # AIMessageChunk is a subclass
                        and (getattr(chunk, "tool_call_chunks", None) or chunk.tool_calls)
                    ):
                        searching_sent = True
                        yield sse("status", {"phase": "searching"})
            except Exception:
                logger.exception("assistant failed in conversation %s", conversation_id)
                yield sse("error", {"message": ERROR_MESSAGE})
                return
            yield sse("done", {"conversation_id": conversation_id, "model": kind})

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.get("/conversations/{conversation_id}")
    async def history(conversation_id: ConversationId, request: Request) -> HistoryOut:
        config: RunnableConfig = {"configurable": {"thread_id": conversation_id}}
        state = await request.app.state.graph.aget_state(config)
        messages: list[HistoryItem] = []
        for m in state.values.get("messages", []):
            if (card := card_of(m)) is not None:
                messages.append(HistoryItem(role="assistant", text="", card=card))
            elif isinstance(m, HumanMessage | AIMessage) and (text := str(m.content)):
                if isinstance(m, HumanMessage):
                    messages.append(HistoryItem(role="shopper", text=text))
                else:
                    messages.append(HistoryItem(role="assistant", text=text))
        return HistoryOut(conversation_id=conversation_id, messages=messages)

    @app.get("/profile")
    def get_profile() -> ProfileOut:
        return profile_out(profile_store.load())

    @app.put("/profile")
    def put_profile(body: ProfileIn) -> ProfileOut:
        current = profile_store.load()
        changes = body.model_dump(exclude_none=True)
        if "held_benefit_ids" in changes:
            changes["held_benefit_ids"] = tuple(changes["held_benefit_ids"])
        updated = replace(current, **changes)
        profile_store.save(updated)
        return profile_out(updated)

    @app.get("/health")
    async def health() -> HealthOut:
        return HealthOut(status="ok", model=kind)

    return app
