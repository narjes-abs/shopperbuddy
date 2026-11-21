"""Shared fixtures: a live API (Demo model, temp threads file) on a free port."""

from __future__ import annotations

import socket
import threading
import time
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import uvicorn

from shopperbuddy.api import create_app
from shopperbuddy.chat_models import DemoChatModel
from shopperbuddy.config import Settings


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port: int = s.getsockname()[1]
    return port


@pytest.fixture
def api_url(tmp_path: Path) -> Iterator[str]:
    settings = Settings(
        model_name="test-model",
        model_base_url="http://localhost:0",
        system_prompt="You are a test assistant.",
        iteration_limit=5,
        threads_path=tmp_path / "data" / "threads.sqlite",
        model_api_key=None,
    )
    app = create_app(settings=settings, model=DemoChatModel(), model_kind="demo")
    port = free_port()
    server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{port}"
    for _ in range(100):
        try:
            if httpx.get(f"{url}/health").status_code == 200:
                break
        except httpx.TransportError:
            time.sleep(0.1)
    else:
        raise RuntimeError("test API did not start")
    yield url
    server.should_exit = True
    thread.join(timeout=10)
