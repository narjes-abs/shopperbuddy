"""HTTP API: streams assistant replies as Server-Sent Events (ADR 0001, ADR 0003)."""

from __future__ import annotations

import json
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Path, Request
from fastapi.responses import StreamingResponse
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage
from langchain_core.runnables import RunnableConfig
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from pydantic import BaseModel, StringConstraints

from shopperbuddy.agent import build_graph
from shopperbuddy.chat_models import ModelKind, make_chat_model
from shopperbuddy.config import Settings, load_settings

logger = logging.getLogger(__name__)

ERROR_MESSAGE = "The assistant could not answer. Please try again."

ConversationId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]


class MessageIn(BaseModel):
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=4000)]


class HistoryItem(BaseModel):
    role: Literal["shopper", "assistant"]
    text: str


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
    if model is None:
        model, model_kind = make_chat_model(settings)
    kind: ModelKind = model_kind or "demo"
    chat_model = model

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.threads_path.parent.mkdir(parents=True, exist_ok=True)
        async with AsyncSqliteSaver.from_conn_string(str(settings.threads_path)) as saver:
            app.state.graph = build_graph(chat_model, saver, settings.system_prompt)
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
            try:
                async for chunk, meta in graph.astream(
                    {"messages": [HumanMessage(body.text)]}, config, stream_mode="messages"
                ):
                    if (
                        meta.get("langgraph_node") == "assistant"
                        and isinstance(chunk, AIMessageChunk)
                        and isinstance(chunk.content, str)
                        and chunk.content
                    ):
                        yield sse("token", {"text": chunk.content})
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
        messages = [
            HistoryItem(role="shopper" if isinstance(m, HumanMessage) else "assistant", text=text)
            for m in state.values.get("messages", [])
            if isinstance(m, HumanMessage | AIMessage) and (text := str(m.content))
        ]
        return HistoryOut(conversation_id=conversation_id, messages=messages)

    @app.get("/health")
    async def health() -> HealthOut:
        return HealthOut(status="ok", model=kind)

    return app
