"""MVP 11: tool switches in the config file, and opt-in LangSmith tracing with redaction.

No test calls the network or needs a key: tracing is checked with a recording handler and a fake
key that is never sent anywhere.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import replace
from datetime import date
from pathlib import Path
from typing import Any

import pytest
from langchain_core.tracers.context import _tracing_v2_is_enabled
from langsmith import utils as ls_utils
from conftest import ScriptedChatModel, tool_call
from fastapi.testclient import TestClient
from langchain_core.callbacks import BaseCallbackHandler
from langchain_core.messages import ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tracers.langchain import LangChainTracer
from langgraph.checkpoint.memory import InMemorySaver
from test_api import make_settings
from test_config import TOML, write_config
from test_flow_api import post

from shopperbuddy.agent import build_graph
from shopperbuddy.api import create_app
from shopperbuddy.catalog import load_catalog
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import load_settings
from shopperbuddy.profile import Profile, ProfileStore
from shopperbuddy.tools import TOOL_NAMES, make_tools
from shopperbuddy.tracing import make_tracer, redact


def tools_with(tmp_path: Path, enabled: dict[str, bool]) -> Any:
    store = ProfileStore(tmp_path / "app.sqlite")
    store.save(Profile(benefits_answered=True))
    return make_tools(load_catalog(), store, lambda: date(2026, 11, 21), tools_enabled=enabled)


# ---- config

def test_tool_flags_are_read_from_the_tools_table(tmp_path: Path) -> None:
    text = TOML + "\n[tools]\nsave_deal = false\nget_product = true\n"
    settings = load_settings(write_config(tmp_path, text), env={})
    assert settings.tools_enabled == {"save_deal": False, "get_product": True}


def test_no_tools_table_leaves_every_tool_on(tmp_path: Path) -> None:
    assert load_settings(write_config(tmp_path), env={}).tools_enabled == {}


def test_a_flag_that_is_not_true_or_false_is_a_config_error_naming_the_tool(tmp_path: Path) -> None:
    path = write_config(tmp_path, TOML + '\n[tools]\nsave_deal = "no"\n')
    with pytest.raises(ValueError, match=r"tools\.save_deal"):
        load_settings(path, env={})


def test_shipped_config_names_only_real_tools_and_leaves_them_on() -> None:
    settings = load_settings(Path("config/shopperbuddy.toml"), env={})
    assert set(settings.tools_enabled) == set(TOOL_NAMES)
    assert all(settings.tools_enabled.values())


# ---- the switch

def test_tool_names_match_the_tools_that_exist(tmp_path: Path) -> None:
    assert {t.name for t in tools_with(tmp_path, {})} == set(TOOL_NAMES)


def test_a_disabled_tool_is_not_in_the_list(tmp_path: Path) -> None:
    names = {t.name for t in tools_with(tmp_path, {"save_deal": False, "get_product": True})}
    assert names == set(TOOL_NAMES) - {"save_deal"}


def test_an_unknown_tool_name_is_a_config_error_naming_it(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match=r"tools\.get_prodcut"):
        tools_with(tmp_path, {"get_prodcut": False})
    settings = replace(make_settings(tmp_path), tools_enabled={"get_prodcut": False})
    with pytest.raises(ValueError, match=r"tools\.get_prodcut"):
        create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")


def test_a_disabled_tool_is_never_run_even_if_the_model_asks_for_it(tmp_path: Path) -> None:
    tools = tools_with(tmp_path, {"get_product": False})
    model = ScriptedChatModel(script=[tool_call("get_product", {"query": "xm5"}), "ok"])
    graph = build_graph(model, InMemorySaver(), "p", tools)
    config: RunnableConfig = {"configurable": {"thread_id": "t"}, "recursion_limit": 10}
    state = asyncio.run(graph.ainvoke({"messages": [("user", "hi")]}, config))
    (message,) = [m for m in state["messages"] if isinstance(m, ToolMessage)]
    assert message.status == "error"
    assert "\"type\": \"product\"" not in str(message.content)  # the tool did not run


# ---- tracing

def test_tracing_is_off_without_a_langsmith_key() -> None:
    assert make_tracer({}) is None
    assert make_tracer({"LANGSMITH_API_KEY": ""}) is None


def test_tracing_is_on_when_the_key_is_set_and_sends_nothing_at_start() -> None:
    tracer = make_tracer({"LANGSMITH_API_KEY": "fake-key-for-tests"})
    assert isinstance(tracer, LangChainTracer)


def test_redact_hides_emails_and_phone_numbers_everywhere_in_the_data() -> None:
    data = {"messages": [{"content": "mail me at jo.doe@example.com or call +49 170 1234567"}], "n": 3}
    out = json.dumps(redact(data))
    assert "jo.doe@example.com" not in out and "1234567" not in out
    assert redact(data)["n"] == 3
    assert "mail me at" in out  # only the details go, not the sentence


def test_redact_leaves_prices_dates_and_ids_alone() -> None:
    data = {"total": "268.99", "arrives_on": "2026-11-24", "id": "sony-wh1000xm5"}
    assert redact(data) == data


class Recorder(BaseCallbackHandler):
    def __init__(self) -> None:
        self.nodes: list[str] = []
        self.tools: list[str] = []
        self.outputs: list[str] = []

    def on_chain_start(self, serialized: Any, inputs: Any, **kwargs: Any) -> None:
        self.nodes.append(str(kwargs.get("name")))

    def on_tool_start(self, serialized: Any, input_str: str, **kwargs: Any) -> None:
        self.tools.append(str(serialized.get("name")))

    def on_tool_end(self, output: Any, **kwargs: Any) -> None:
        self.outputs.append(str(getattr(output, "content", output)))


def test_a_traced_turn_shows_the_router_the_tool_calls_and_their_results(tmp_path: Path) -> None:
    recorder = Recorder()
    app = create_app(
        make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo", tracer=recorder
    )
    with TestClient(app) as client:
        client.put("/profile", json={"held_benefit_ids": [], "benefits_answered": True})
        post(client, "Best price for Sony WH-1000XM5")
    assert "router" in recorder.nodes
    assert recorder.tools[:2] == ["get_product", "get_cached_deal"]
    assert any('"type": "deal"' in o for o in recorder.outputs)


def test_langchain_own_tracing_switches_are_turned_off_at_app_start(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name in ("LANGSMITH_TRACING", "LANGCHAIN_TRACING_V2", "LANGCHAIN_TRACING"):
        monkeypatch.setenv(name, "true")
    getattr(ls_utils.get_env_var, "cache_clear")()  # LangSmith reads each variable once per process
    create_app(make_settings(tmp_path), DemoChatModel(catalog=load_catalog()), "demo")
    assert _tracing_v2_is_enabled() is False


def test_the_tracer_client_redacts_and_hides_metadata() -> None:
    tracer = make_tracer({"LANGSMITH_API_KEY": "fake-key-for-tests"})
    assert isinstance(tracer, LangChainTracer)
    client: Any = tracer.client
    assert client._anonymizer is redact
    assert client._hide_metadata is True


@pytest.mark.parametrize(
    ("text", "gone"),
    [
        ("key lsv2_pt_0123456789abcdef0123456789abcdef_ab", "lsv2_pt_0123"),
        ("call 0170 1234567", "1234567"),
        ("call 0170/1234567", "1234567"),
        ("sk-abcdefghijklmnopqrstuvwx", "abcdefghijkl"),
        ("ghp_abcdefghijklmnopqrstuvwx", "abcdefghijkl"),
        ("mail a.b@example.co.uk now", "a.b@example"),
    ],
)
def test_redact_removes_emails_phones_and_key_like_tokens(text: str, gone: str) -> None:
    out = redact(text)
    assert gone not in out and "[redacted]" in out


def test_redact_leaves_order_style_number_groups_alone() -> None:
    assert redact("order 1000 2000 3000") == "order 1000 2000 3000"


def test_a_switched_off_step_is_not_reported_as_not_in_the_catalog(tmp_path: Path) -> None:
    settings = replace(make_settings(tmp_path), tools_enabled={"get_product": False})
    app = create_app(settings, DemoChatModel(catalog=load_catalog()), "demo")
    with TestClient(app) as client:
        events = post(client, "Best price for Sony WH-1000XM5")
    text = "".join(d["text"] for name, d in events if name == "token")
    assert "switched off" in text
    assert "could not find" not in text
