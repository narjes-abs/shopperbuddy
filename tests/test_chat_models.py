"""Chat model choice (Demo vs OpenRouter) and the Demo model's streaming."""

from __future__ import annotations

import asyncio
import re
from dataclasses import replace

from langchain_core.messages import HumanMessage

from shopperbuddy.chat_models import make_chat_model
from shopperbuddy.config import DEFAULT_CONFIG, Settings, load_settings


def settings(key: str | None) -> Settings:
    return replace(load_settings(DEFAULT_CONFIG, env={}), model_api_key=key)


def test_default_config_file_loads() -> None:
    assert load_settings(DEFAULT_CONFIG, env={}).iteration_limit == 10


def test_no_key_gives_demo_model() -> None:
    _, kind = make_chat_model(settings(None))
    assert kind == "demo"


def test_key_gives_openrouter_model() -> None:
    _, kind = make_chat_model(settings("k"))
    assert kind == "openrouter"


def test_demo_reply_streams_in_chunks_without_digits_or_currency() -> None:
    model, _ = make_chat_model(settings(None))

    async def collect() -> list[str]:
        return [
            str(chunk.content)
            async for chunk in model.astream([HumanMessage("hello")])
        ]

    chunks = asyncio.run(collect())
    assert len(chunks) > 1
    assert not re.search(r"[0-9€$£]", "".join(chunks))
