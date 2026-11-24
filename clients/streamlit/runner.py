"""The runner picker at the ask bar: what runs the agent (Demo, OpenRouter or Claude CLI)."""

from __future__ import annotations

import httpx
import streamlit as st
from api_client import API_DOWN, ApiClient


def render_runner(client: ApiClient) -> None:
    """A popover next to the profiling level: one button per allowed runner, the active one primary.

    A new choice is checked by the API first. On a failed check the active runner stays and the
    reason shows in the popover. Draws nothing when the developer panel is off or the API is down.
    """
    models = client.models()
    if models is None:
        return
    active = models["active"]
    with st.popover(active["label"], key="runner-mode"):
        for number, choice in enumerate(models["choices"]):
            current = choice["id"] == active["id"]
            picked = st.button(
                choice["label"], key=f"runner-choice-{number}", type="primary" if current else "secondary",
                width="stretch",
            )
            if picked and not current:
                try:
                    with st.spinner("Checking…"):
                        status, result = client.switch_model(choice["id"])
                except httpx.HTTPError:
                    st.error(API_DOWN)
                    return
                if status == 200:
                    st.rerun()
                st.error(f"Not switched: {result['reason']}.")
