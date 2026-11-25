"""HTTP API: streams assistant replies as Server-Sent Events (ADR 0001, ADR 0003)."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import unicodedata
from collections.abc import AsyncIterator, Callable, Sequence
from contextlib import asynccontextmanager
from dataclasses import replace
from datetime import UTC, date, datetime
from typing import Annotated, Any, Literal

from fastapi import FastAPI, Header, HTTPException, Path, Query, Request, Response
from fastapi.responses import JSONResponse, StreamingResponse
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.language_models import BaseChatModel
from langchain_core.messages import AIMessage, AIMessageChunk, HumanMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langsmith import utils as ls_utils
from langgraph.checkpoint.sqlite.aio import AsyncSqliteSaver
from langgraph.errors import GraphRecursionError
from langgraph.types import Command
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator

from shopperbuddy.agent import FOUND_TYPES, TOOL_FAILED, TurnOutcome, build_graph, is_advice
from shopperbuddy.budget import BUDGET_HIT_TYPE, WRAP_UP_TEXT, TurnSpend
from shopperbuddy.catalog import Catalog, benefit_label, load_catalog
from shopperbuddy.open_catalog import make_open_catalog
from shopperbuddy.chat_models import ModelKind
from shopperbuddy.config import Settings, load_settings
from shopperbuddy.conversations import (
    ConversationIndex,
    first_shopper_text,
    last_result_of,
    stamp,
)
from shopperbuddy.deal_cache import DealCache
from shopperbuddy.deals import check_default_metrics, product_detail
from shopperbuddy.models import ModelFactory, ModelRegistry, UnknownModel, default_factory, start_model
from shopperbuddy.pricing import SavingThresholds
from shopperbuddy.guard import clean_input, has_injection
from shopperbuddy.locale import region_of
from shopperbuddy.memory import MemoryStore, ask_note, facts_message, resolve_subject
from shopperbuddy.profile import MAX_LEVEL, MIN_LEVEL, Profile, ProfileStore
from shopperbuddy.settings_registry import SETTINGS, SettingError, SettingsEditor, SettingsStore, edit
from shopperbuddy.stream_events import (
    BudgetHitEvent,
    ErrorEvent,
    FinalEvent,
    PartialResultEvent,
    SETTING_EVENTS,
    StatusEvent,
    StopReason,
    TokenEvent,
    label_of,
)
from shopperbuddy.suggestions import SUGGESTIONS
from shopperbuddy.tools import check_tool_switches, make_tools
from shopperbuddy.tracing import install_log_redaction, make_tracer
from shopperbuddy.trend_store import Source, TrendService

logger = logging.getLogger(__name__)

INTERRUPTED_MESSAGE = "This answer was interrupted. Please ask again."
LIMIT_MESSAGE = "I stopped after too many steps. Please ask again in a simpler way."
ERROR_MESSAGE = "The assistant could not answer. Please try again."

ConversationId = Annotated[str, Path(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
TrendCardId = Annotated[str, Path(pattern=r"^[A-Za-z0-9:_-]{1,96}$")]  # same as AboutIn.id
ProductId = Annotated[str, Path(pattern=r"^[a-z0-9-]{1,64}$")]


class AboutIn(BaseModel):
    """The item a conversation is about; the server loads it, the client sends no facts."""

    model_config = ConfigDict(extra="forbid")
    kind: Literal["product", "trend"]
    id: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9:_-]{1,96}$")]  # a trend card id has colons


class MessageIn(BaseModel):
    about: AboutIn | None = None
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]  # longest: [chat]

    @field_validator("text", mode="after")
    @classmethod
    def safe_text(cls, text: str) -> str:
        """Control characters are dropped; text that tries to steer the model is refused."""
        text = clean_input(text).strip()
        if not text:
            raise ValueError("That message cannot be processed.")
        if has_injection(text):
            raise ValueError("That message cannot be processed.")
        return text


class HistoryItem(BaseModel):
    role: Literal["shopper", "assistant"]
    text: str
    card: dict[str, Any] | None = None
    advice: bool = False  # general advice: no tool backs this text (see agent.is_advice)


class BenefitOut(BaseModel):
    id: str
    name: str
    shop: str | None
    label: str  # where it counts and what it gives, e.g. "ShoeBox club coupon · €5 off"


class MemoryOut(BaseModel):
    id: int
    scope: str
    subject: str
    text: str
    confidence: float
    saved_at: str


class MemoriesOut(BaseModel):
    items: list[MemoryOut]


class ProfileOut(BaseModel):
    assumption_level: int
    held_benefit_ids: list[str]
    benefits_answered: bool
    available_benefits: list[BenefitOut]
    country: str
    currency: str
    display_name: str | None
    onboarding_seen: bool
    bank_providers: list[str]
    memberships: list[str]
    contracts: list[str]


MAX_NAME = 40


class ProfileIn(BaseModel):
    """Any subset of the settings; unknown fields and unknown benefit ids are rejected (422)."""

    model_config = ConfigDict(extra="forbid")
    assumption_level: Annotated[int, Field(ge=MIN_LEVEL, le=MAX_LEVEL, strict=True)] | None = None
    held_benefit_ids: list[str] | None = None
    benefits_answered: bool | None = None
    locale: str | None = None  # e.g. de-DE: sets country and currency
    display_name: str | None = None  # trimmed; "" clears it; None leaves it as it was
    onboarding_seen: Annotated[bool, Field(strict=True)] | None = None
    bank_providers: list[str] | None = None  # checked like the agent's changes (settings_registry)
    memberships: list[str] | None = None
    contracts: list[str] | None = None

    @field_validator("display_name")
    @classmethod
    def clean_name(cls, name: str | None) -> str | None:
        if name is None:
            return None
        name = name.strip()
        if len(name) > MAX_NAME or any(unicodedata.category(c) == "Cc" for c in name):
            raise ValueError(f"a name is 1 to {MAX_NAME} characters without control characters")
        return name

    @field_validator("held_benefit_ids")
    @classmethod
    def no_duplicates(cls, ids: list[str] | None) -> list[str] | None:
        return None if ids is None else list(dict.fromkeys(ids))


# The graph nodes whose model output is the shopper-facing reply (see `agent.build_graph`).
ASSISTANT_NODES = {"assistant", "clarify"}
# Nodes whose reply arrives whole (never as tokens): the fixed wrap-up line, and general advice,
# which is checked for prices before it is sent.
WHOLE_REPLY_NODES = {"wrap_up", "advise"}
CARD_TYPES = {"deal", "question", "compare", "offer"}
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
    pending_question: dict[str, Any] | None = None  # a quick question waiting for /answer
    outcome: TurnOutcome | None = None  # how the last turn went; None before the first one
    about: dict[str, Any] | None = None  # the item the conversation started with (UX 11)


class AnswerIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    choice: Annotated[str, StringConstraints(min_length=1, max_length=64)]


class MemoryMoveIn(BaseModel):
    """A correction: the scope the memory belongs at (and its category or product id)."""

    model_config = ConfigDict(extra="forbid")
    scope: Literal["profile", "category", "product"]
    subject: str = ""


class ConversationOut(BaseModel):
    id: str
    title: str
    updated_at: str
    last_result: dict[str, str] | None
    about: dict[str, Any] | None


class ConversationsOut(BaseModel):
    conversations: list[ConversationOut]


class HealthOut(BaseModel):
    status: Literal["ok"]
    model: ModelKind
    model_id: str
    catalog_version: str  # changes whenever the catalog's offers change ("sample" for the sample)
    deal_fresh_hours: int  # [cache] deal_fresh_hours: how long the client may show its cached page data
    max_message_chars: int  # [chat] max_message_chars: the longest message the API takes


class ModelOut(BaseModel):
    id: str
    label: str
    backend: str


class ModelsOut(BaseModel):
    active: ModelOut
    choices: list[ModelOut]
    panel: bool


class SwitchIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str


def sse(event: str, data: dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def create_app(
    settings: Settings | None = None,
    model: BaseChatModel | None = None,
    model_kind: ModelKind | None = None,
    now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
    model_factory: ModelFactory | None = None,
    today_fn: Callable[[], date] = date.today,
    catalog: Catalog | None = None,
    tracer: BaseCallbackHandler | None = None,
    trend_sources: Sequence[Source] | None = None,
) -> FastAPI:
    """Build the app. With no model given, `start_model(settings, catalog)` picks one.

    `now_fn` is the clock for the conversation index (injected like `today_fn` in the tools).
    """
    # aiosqlite logs each statement with its values at DEBUG, which would hold the shopper's words.
    logging.getLogger("aiosqlite").setLevel(logging.WARNING)
    settings = settings or load_settings()
    catalog = catalog or load_catalog(settings.snapshot_path)
    check_default_metrics(catalog, settings.default_metrics)
    check_tool_switches(settings.tools_enabled)
    install_log_redaction()
    # Our redacting tracer is the only way a run is traced: LangChain's own switches stay off.
    for switch in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        os.environ[switch] = "false"
    getattr(ls_utils.get_env_var, "cache_clear")()  # LangSmith reads each variable once
    tracer = tracer or make_tracer(os.environ)
    if model is None:
        model, model_kind = start_model(settings, catalog)
    kind: ModelKind = model_kind or "demo"
    chat_model = model
    registry = ModelRegistry(
        settings, model, kind, model_factory or default_factory(settings, catalog)
    )
    profile_store = ProfileStore(settings.app_path)
    index = ConversationIndex(settings.app_path)
    trend_service = TrendService(
        settings, catalog, profile_store,
        SavingThresholds(settings.big_saving_share, settings.big_saving_amount, settings.runner_up_margin),
        live_sources=trend_sources,
    )
    memory_store = MemoryStore(settings.app_path)
    open_catalog = make_open_catalog(settings, catalog, now_fn)
    settings_store = SettingsStore(settings.app_path)
    editor = SettingsEditor(profile_store, settings_store, catalog, now_fn)

    def live_trend(card_id: str) -> dict[str, Any] | None:
        """A stored trend card that has not ended, else None (the clock is `now_fn`)."""
        card = trend_service.card(card_id)
        if card is None or datetime.fromisoformat(card["expires_at"]) <= now_fn():
            return None
        return card

    def profile_out(profile: Profile) -> ProfileOut:
        return ProfileOut(
            assumption_level=profile.assumption_level,
            held_benefit_ids=list(profile.held_benefit_ids),
            benefits_answered=profile.benefits_answered,
            available_benefits=[
                BenefitOut(id=b.id, name=b.name, shop=b.shop, label=benefit_label(b, catalog.currency))
                for b in catalog.shop_benefits
            ],
            country=profile.country or catalog.country,
            currency=profile.currency or catalog.currency,
            display_name=profile.display_name,
            onboarding_seen=profile.onboarding_seen,
            bank_providers=list(profile.bank_providers),
            memberships=list(profile.memberships),
            contracts=list(profile.contracts),
        )

    async def fill_index_from_threads(saver: AsyncSqliteSaver) -> None:
        """Give a row to each conversation in the threads file that the index lacks."""
        known = index.ids()
        newest: dict[str, Any] = {}
        # shortcut: lists every checkpoint once at start; fine for a local file, page it if it grows.
        async for found in saver.alist(None):  # newest checkpoint of a thread comes first
            thread_id = str(found.config["configurable"]["thread_id"])
            if thread_id not in known and thread_id not in newest:
                newest[thread_id] = found
        rows = []
        for thread_id, found in newest.items():
            messages = found.checkpoint["channel_values"].get("messages", [])
            text = first_shopper_text(messages)
            if text is None:
                continue
            cards = [c for m in messages if (c := card_of(m, {"deal", "compare"})) is not None]
            results = [r for c in cards if (r := last_result_of(c)) is not None]
            rows.append(
                (
                    thread_id,
                    text,
                    datetime.fromisoformat(found.checkpoint["ts"]),
                    results[-1] if results else None,
                )
            )
        index.fill_missing(rows)

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        settings.threads_path.parent.mkdir(parents=True, exist_ok=True)
        thresholds = SavingThresholds(
            settings.big_saving_share, settings.big_saving_amount, settings.runner_up_margin
        )
        tools = make_tools(
            catalog,
            profile_store,
            today_fn,
            thresholds,
            DealCache(settings.app_path),
            now_fn,
            settings.deal_fresh_hours,
            settings.price_stale_days,
            settings.default_metrics,
            settings.tools_enabled,
            memory_store,
            live_trend,
            open_catalog,
        )
        async with AsyncSqliteSaver.from_conn_string(str(settings.threads_path)) as saver:
            app.state.graph = build_graph(chat_model, saver, settings.system_prompt, tools, route=True,
                memory_note=lambda stage: ask_note(profile_store, stage),
                memory_facts=lambda: facts_message(memory_store.recall()),
            )
            await fill_index_from_threads(saver)
            app.state.trends = trend_service
            timer = (
                asyncio.create_task(trend_service.background(now_fn, today_fn))
                if settings.trends.refresh == "background"
                else None
            )
            try:
                yield
            finally:
                if timer is not None:
                    timer.cancel()

    app = FastAPI(lifespan=lifespan)

    def turn_config(
        conversation_id: str, question: dict[str, Any] | None = None, about: dict[str, str] | None = None
    ) -> tuple[RunnableConfig, str]:
        turn_model, turn_kind = registry.current()  # read once: a turn never mixes models
        config: RunnableConfig = {
            "configurable": {
                "thread_id": conversation_id,
                "model": turn_model,
                "spend": TurnSpend(settings.budget),  # fresh per turn
            },
            "recursion_limit": settings.iteration_limit,
        }
        if about is not None:  # a product by name, an outside offer by id (never its facts)
            config["configurable"]["about_trend" if about["kind"] == "trend" else "about"] = (
                about["id"] if about["kind"] == "trend" else about["name"]
            )
        if question is not None and "level" in question:  # the level that asked decides the resume
            config["configurable"]["assumption_level"] = question["level"]
        if tracer is not None:
            config["callbacks"] = [tracer]
        return config, turn_kind

    async def open_question(graph: Any, conversation_id: str) -> dict[str, Any] | None:
        """The quick question this conversation waits on (a LangGraph interrupt), or None."""
        state = await graph.aget_state({"configurable": {"thread_id": conversation_id}})
        for task in state.tasks:
            for pending in task.interrupts:
                if isinstance(pending.value, dict):
                    return dict(pending.value)
        return None

    async def close_open_tool_calls(
        graph: Any, config: RunnableConfig, result: dict[str, str] = TOOL_FAILED, status: str = "error"
    ) -> None:
        """After the limit the thread ends on tool calls nobody answered, which a real model
        rejects on the next turn. Answer each one with an error result so the thread stays valid."""
        messages = (await graph.aget_state(config)).values.get("messages", [])
        answered = {m.tool_call_id for m in messages if isinstance(m, ToolMessage)}
        closing = [
            ToolMessage(content=json.dumps(result), tool_call_id=call["id"], name=call["name"], status=status)
            for m in messages[-1:]
            if isinstance(m, AIMessage)
            for call in m.tool_calls
            if call["id"] not in answered
        ]
        if closing:
            await graph.aupdate_state(config, {"messages": closing}, as_node="tools")

    live: set[str] = set()  # conversations with a turn running in this process

    async def end_turn(graph: Any, config: RunnableConfig, update: dict[str, Any]) -> None:
        """Mark the turn done when it ended outside the graph (error, timeout, skipped question),
        so the next turn does not take it for one cut off by a stop."""
        await graph.aupdate_state(config, {"turn": "done", "resume": False, **update}, as_node="finish")

    async def run_turn(
        graph: Any,
        conversation_id: str,
        graph_input: Any,
        config: RunnableConfig,
        turn_kind: str,
        progress: bool = False,
    ) -> AsyncIterator[str]:
        """One turn as SSE. The plain stream (ADR 0003) and the progress stream
        (docs/progress-stream.md) read the same graph run; `progress` picks the events."""
        spend: TurnSpend = config["configurable"]["spend"]
        searching_sent = False
        last_result: dict[str, str] | None = None
        cards: list[dict[str, Any]] = []
        text: list[str] = []
        stopped: StopReason | None = None
        round_label, round_total, round_done = "", 0, 0
        outcome: TurnOutcome = "failed"
        advice = False
        live.add(conversation_id)
        try:
            async with asyncio.timeout(settings.budget.turn_timeout_s):
                async for mode, payload in graph.astream(graph_input, config, stream_mode=["messages", "custom"]):
                    if mode == "custom":
                        kind, value = payload
                        if not progress:
                            continue
                        if kind == "tools_start":
                            round_label, round_total, round_done = label_of(value), len(value), 0
                            yield StatusEvent(label=round_label, done=0, total=round_total).sse()
                        elif kind == "stage":  # a Deal search stage (deal_stages.py)
                            yield StatusEvent(label=value, done=round_done, total=round_total).sse()
                        elif kind == "tool_done":
                            round_done += 1
                            yield StatusEvent(label=round_label, done=round_done, total=round_total).sse()
                            if (card := card_of(value, CARD_TYPES)) is not None:
                                yield PartialResultEvent(card=card).sse()
                            if (setting := card_of(value, set(SETTING_EVENTS))) is not None:
                                yield SETTING_EVENTS[setting["type"]].model_validate(setting).sse()
                        continue
                    chunk, meta = payload
                    node = meta.get("langgraph_node")
                    if node == "tools":
                        if (card := card_of(chunk, STREAM_TYPES)) is not None:
                            cards.append(card)
                            if not progress:
                                yield sse("result", card)
                            last_result = last_result_of(card) or last_result
                    elif (
                        node in ASSISTANT_NODES
                        and isinstance(chunk, AIMessageChunk)
                        and isinstance(chunk.content, str)
                        and chunk.content
                    ) or (node in WHOLE_REPLY_NODES and isinstance(chunk, AIMessage) and isinstance(chunk.content, str)):
                        advice = advice or is_advice(chunk)
                        # A whole reply after streamed text starts a new paragraph.
                        piece = ("\n\n" if text and node in WHOLE_REPLY_NODES else "") + str(chunk.content)
                        text.append(piece)
                        yield TokenEvent(text=piece).sse() if progress else sse("token", {"text": piece})
                    if (
                        not progress
                        and not searching_sent
                        and node in ASSISTANT_NODES
                        and isinstance(chunk, AIMessage)  # AIMessageChunk is a subclass
                        and (getattr(chunk, "tool_call_chunks", None) or chunk.tool_calls)
                    ):
                        searching_sent = True
                        yield sse("status", {"phase": "searching"})
            if (question := await open_question(graph, conversation_id)) is not None:
                cards.append(question)  # the run stopped here and waits for /answer
                yield PartialResultEvent(card=question).sse() if progress else sse("result", question)
                outcome = "question"
            else:
                outcome = (await graph.aget_state(config)).values.get("outcome", "none")
            stopped = spend.hit
        except TimeoutError:
            logger.warning("turn timeout hit in conversation %s", conversation_id)
            await close_open_tool_calls(graph, config, {"type": BUDGET_HIT_TYPE, "limit": "timeout"}, "success")
            outcome = "found" if any(c.get("type") in FOUND_TYPES for c in cards) else "none"
            await end_turn(graph, config, {"messages": [AIMessage(WRAP_UP_TEXT)], "outcome": outcome})
            stopped = "timeout"
            text.append(WRAP_UP_TEXT)
            yield TokenEvent(text=WRAP_UP_TEXT).sse() if progress else sse("token", {"text": WRAP_UP_TEXT})
        except GraphRecursionError:
            logger.warning("iteration limit hit in conversation %s", conversation_id)
            await close_open_tool_calls(graph, config)
            await end_turn(graph, config, {"outcome": "failed"})
            if not progress:
                yield sse("error", {"message": LIMIT_MESSAGE})
                return
            stopped = "steps"
        except Exception:
            logger.exception("assistant failed in conversation %s", conversation_id)
            try:
                await end_turn(graph, config, {"outcome": "failed"})
            except Exception:
                logger.exception("could not mark the failed turn in conversation %s", conversation_id)
            yield ErrorEvent(message=ERROR_MESSAGE).sse() if progress else sse("error", {"message": ERROR_MESSAGE})
            return
        finally:
            live.discard(conversation_id)
        if last_result is not None:
            index.set_last_result(conversation_id, last_result)
        if not progress:
            yield sse("done", {"conversation_id": conversation_id, "model": turn_kind, "outcome": outcome, "advice": advice})
            return
        if stopped is not None:
            yield BudgetHitEvent(limit=stopped, message=WRAP_UP_TEXT).sse()
        shown = [c for c in cards if c.get("type") != "none"]
        yield FinalEvent(
            conversation_id=conversation_id,
            model=turn_kind,
            text="".join(text),
            cards=cards,
            card=shown[-1] if shown else None,
            more_available=stopped is not None,
            outcome=outcome,
            advice=advice,
        ).sse()

    @app.post("/conversations/{conversation_id}/messages")
    async def send_message(
        conversation_id: ConversationId, body: MessageIn, request: Request, progress: bool = False
    ) -> StreamingResponse:
        if len(body.text) > settings.max_message_chars:
            raise HTTPException(
                status_code=422, detail=f"A message holds at most {settings.max_message_chars} characters."
            )
        graph = request.app.state.graph
        started: dict[str, str] | None = None
        if body.about is not None and not index.exists(conversation_id):  # about counts on the first message only
            if body.about.kind == "trend":
                offer = live_trend(body.about.id)
                if offer is None:
                    raise HTTPException(status_code=422, detail="That offer is not available.")
                started = {"kind": "trend", "id": offer["id"], "name": offer["title"]}
            else:
                product = next((p for p in open_catalog.current().products if p.id == body.about.id), None)
                if product is None:
                    raise HTTPException(status_code=422, detail="That product is not in the catalog.")
                started = {"kind": "product", "id": product.id, "name": product.name}
        # shortcut: small blocking SQLite writes in async handlers; use to_thread if they grow.
        index.touch(conversation_id, body.text, now_fn(), started)
        about = index.about_of(conversation_id)  # the first message's item, whatever this one sent
        config, turn_kind = turn_config(conversation_id, about=about)

        async def events() -> AsyncIterator[str]:
            question = await open_question(graph, conversation_id)
            if question is not None:
                # A button label answers the open question; any other message closes it unsaved.
                label_ids = {c["label"].casefold(): c["id"] for c in question["choices"]}
                chosen = label_ids.get(body.text.casefold())
                if chosen is not None:
                    resume_config, _ = turn_config(conversation_id, question, about)
                    async for event in run_turn(
                        graph, conversation_id, Command(resume=chosen), resume_config, turn_kind, progress
                    ):
                        yield event
                    return
                # Answer the waiting tool call as skipped; no model turn runs for it.
                await close_open_tool_calls(graph, config, {"type": "skipped"}, "success")
                await end_turn(graph, config, {"outcome": "none"})
            async for event in run_turn(
                graph, conversation_id, {"messages": [HumanMessage(body.text)]}, config, turn_kind, progress
            ):
                yield event

        return StreamingResponse(events(), media_type="text/event-stream")

    @app.post("/conversations/{conversation_id}/answer")
    async def answer_question(
        conversation_id: ConversationId, body: AnswerIn, request: Request, progress: bool = False
    ) -> StreamingResponse:
        """Answer the open quick question with one of its choice ids; the run then continues."""
        graph = request.app.state.graph
        question = await open_question(graph, conversation_id)
        if question is None:
            raise HTTPException(status_code=409, detail="No question is waiting.")
        if body.choice not in {c["id"] for c in question["choices"]}:
            raise HTTPException(status_code=422, detail="That choice was not offered.")
        about = index.about_of(conversation_id)
        config, turn_kind = turn_config(conversation_id, question, about)
        return StreamingResponse(
            run_turn(graph, conversation_id, Command(resume=body.choice), config, turn_kind, progress),
            media_type="text/event-stream",
        )

    @app.get("/conversations")
    def list_conversations(
        limit: Annotated[int, Query(ge=1, le=50)] = 20,
    ) -> ConversationsOut:
        return ConversationsOut(
            conversations=[ConversationOut(**row) for row in index.recent(limit)]
        )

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
                    messages.append(HistoryItem(role="assistant", text=text, advice=is_advice(m)))
        pending = await open_question(request.app.state.graph, conversation_id)
        outcome: TurnOutcome | None = state.values.get("outcome")
        if pending is not None:
            outcome = "question"
        elif state.values.get("turn") == "running" and conversation_id not in live:
            outcome = "interrupted"  # the process stopped during that turn
            if messages and messages[-1].role == "shopper":
                messages.append(HistoryItem(role="assistant", text=INTERRUPTED_MESSAGE))
        return HistoryOut(
            conversation_id=conversation_id,
            messages=messages,
            pending_question=pending,
            about=index.about_of(conversation_id),
            outcome=outcome,
        )

    @app.get("/memories")
    def get_memories() -> MemoriesOut:
        return MemoriesOut(
            items=[
                MemoryOut(id=m.id, scope=m.scope, subject=m.subject, text=m.text,
                          confidence=m.confidence, saved_at=stamp(m.saved_at))
                for m in memory_store.recall()
            ]
        )

    @app.patch("/memories/{memory_id}")
    def move_memory(memory_id: int, body: MemoryMoveIn) -> MemoryOut:
        """A correction: move a memory to the scope it really belongs at."""
        subject = resolve_subject(open_catalog.current(), body.scope, body.subject)
        if subject is None:
            raise HTTPException(status_code=422, detail="Unknown or missing category or product.")
        moved = memory_store.move(memory_id, body.scope, subject)
        if moved is None:
            raise HTTPException(status_code=404, detail="No such memory.")
        return MemoryOut(id=moved.id, scope=moved.scope, subject=moved.subject, text=moved.text,
                         confidence=moved.confidence, saved_at=stamp(moved.saved_at))

    @app.delete("/memories/{memory_id}", status_code=204)
    def delete_memory(memory_id: int) -> Response:
        if not memory_store.forget(memory_id):
            raise HTTPException(status_code=404, detail="No such memory.")
        return Response(status_code=204)

    @app.get("/profile")
    def get_profile(
        accept_language: Annotated[str | None, Header()] = None,
    ) -> ProfileOut:
        profile = profile_store.load()
        region = region_of(accept_language)
        if not profile.country and region is not None:  # inferred once; never asked
            _, profile = profile_store.update(
                lambda current: current
                if current.country
                else replace(current, country=region.country, currency=region.currency)
            )
        return profile_out(profile)

    @app.put("/profile")
    def put_profile(body: ProfileIn) -> ProfileOut:
        current = profile_store.load()
        unknown = sorted(set(body.held_benefit_ids or []) - {b.id for b in catalog.shop_benefits})
        if unknown:  # checked against this app's catalog (422, like the other bad values)
            raise HTTPException(status_code=422, detail=f"unknown benefit ids: {unknown}")
        changes = body.model_dump(exclude_none=True, exclude={"locale"})
        if body.locale is not None:
            region = region_of(body.locale)
            if region is None:
                raise HTTPException(status_code=422, detail="unknown locale")
            changes.update(country=region.country, currency=region.currency)
        if changes.get("display_name") == "":
            changes["display_name"] = None
        if "held_benefit_ids" in changes:
            changes["held_benefit_ids"] = tuple(changes["held_benefit_ids"])
        for key in ("bank_providers", "memberships", "contracts"):
            if key in changes:
                try:
                    changes[key] = getattr(edit(current, key, "set", changes[key], catalog), key)
                except SettingError as problem:
                    raise HTTPException(status_code=422, detail=str(problem)) from problem
        _, updated = profile_store.update(lambda latest: replace(latest, **changes))
        settings_store.touch([k for k in changes if k in SETTINGS], "user", now_fn())
        return profile_out(updated)

    @app.get("/settings")
    def get_settings() -> dict[str, list[dict[str, Any]]]:
        """Every setting the agent may edit: its kind, value, and who wrote it last."""
        profile, meta = profile_store.load(), settings_store.meta()
        return {"items": [
            {"key": s.key, "kind": s.kind, "label": s.label,
             "value": list(v) if isinstance(v := getattr(profile, s.key), tuple) else v,
             "source": meta.get(s.key, {}).get("source"), "updated_at": meta.get(s.key, {}).get("updated_at")}
            for s in SETTINGS.values()
        ]}

    @app.get("/settings/suggestions")
    def get_setting_suggestions() -> dict[str, list[dict[str, Any]]]:
        return {"suggestions": settings_store.pending()}

    @app.post("/settings/suggestions/{suggestion_id}/accept")
    def accept_setting_suggestion(suggestion_id: int) -> dict[str, Any]:
        """Apply a pending suggestion; answers with the `setting_changed` card (its id can be undone)."""
        try:
            applied = editor.accept(suggestion_id)
        except SettingError as problem:  # the profile moved on since it was suggested
            raise HTTPException(status_code=409, detail=str(problem)) from problem
        if applied is None:
            raise HTTPException(status_code=404, detail="No such pending suggestion.")
        return applied

    @app.post("/settings/suggestions/{suggestion_id}/dismiss", status_code=204)
    def dismiss_setting_suggestion(suggestion_id: int) -> Response:
        if not editor.dismiss(suggestion_id):
            raise HTTPException(status_code=404, detail="No such pending suggestion.")
        return Response(status_code=204)

    @app.post("/settings/changes/{change_id}/undo")
    def undo_setting_change(change_id: int) -> ProfileOut:
        """Put the values from before an applied change back."""
        outcome = editor.undo(change_id)
        if outcome == "missing":
            raise HTTPException(status_code=404, detail="No such change.")
        if outcome == "already":
            raise HTTPException(status_code=409, detail="That change was already undone.")
        return profile_out(profile_store.load())

    @app.get("/suggestions")
    def get_suggestions() -> dict[str, list[dict[str, str]]]:
        return {"suggestions": [{"id": s.id, "label": s.label, "text": s.text} for s in SUGGESTIONS]}

    @app.get("/products/{product_id}")
    def get_product(product_id: ProductId) -> dict[str, Any]:
        thresholds = SavingThresholds(
            settings.big_saving_share, settings.big_saving_amount, settings.runner_up_margin
        )
        detail = product_detail(open_catalog.current(), product_id, profile_store.load(), today_fn(), thresholds)
        if detail is None:
            raise HTTPException(status_code=404, detail="Not in the catalog.")
        return detail.to_json()

    @app.get("/trends")
    def get_trends() -> dict[str, Any]:
        """The newest stored trend set, built from the sample catalog when missing or out of date.
        Never touches the network."""
        return trend_service.served(now_fn(), today_fn())

    @app.get("/trends/{card_id}")
    def get_trend(card_id: TrendCardId) -> dict[str, Any]:
        """One trend card from the kept sets. 404 when no kept set has it, 410 once it has expired."""
        card = trend_service.card(card_id)
        if card is None:
            raise HTTPException(status_code=404, detail="No such trend card.")
        if datetime.fromisoformat(card["expires_at"]) <= now_fn():
            raise HTTPException(status_code=410, detail="This trend card has ended.")
        return {"card": card}

    @app.get("/health")
    async def health() -> HealthOut:
        return HealthOut(
            status="ok", model=registry.active().backend, model_id=registry.active().id,
            catalog_version=catalog.version,
            deal_fresh_hours=settings.deal_fresh_hours,
            max_message_chars=settings.max_message_chars,
        )

    def model_out(active: Any) -> ModelOut:
        return ModelOut(id=active.id, label=active.label, backend=active.backend)

    @app.get("/models")
    def get_models() -> ModelsOut:
        panel = settings.developer_panel
        return ModelsOut(
            active=model_out(registry.active()),
            choices=[model_out(c) for c in registry.choices()] if panel else [],
            panel=panel,
        )

    @app.put("/models/active", response_model=None)
    async def put_active_model(body: SwitchIn) -> Any:
        if not settings.developer_panel:
            raise HTTPException(status_code=403, detail="The developer panel is off.")
        try:
            result = await registry.switch(body.id)
        except UnknownModel:
            raise HTTPException(status_code=404, detail="Unknown model id.") from None
        if not result.ok:
            return JSONResponse(result.to_json(), status_code=409)
        return {"active": model_out(registry.active()).model_dump(), "check": result.to_json()}

    return app
