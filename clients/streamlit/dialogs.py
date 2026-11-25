"""Settings dialog and the breakdown table. Bodies are plain functions; `st.dialog` only wraps them.

Catalog text is untrusted: everything put into HTML goes through html.escape.
"""

from __future__ import annotations

from html import escape
from typing import Any, Literal

import data_cache
import httpx
import mascot
import streamlit as st
from api_client import API_DOWN, ApiClient
from cards_view import md_escape, money
from mascot import MascotState


def signed_money(amount: str, currency: str) -> str:
    """"-20.00" -> "-€20.00"; the sign goes before the symbol."""
    if amount.startswith("-"):
        return "-" + money(amount[1:], currency)
    return money(amount, currency)


def breakdown_html(lines: list[dict[str, Any]], currency: str, total: str) -> str:
    rows = "".join(
        f"<tr><td>{escape(line['description'])}</td>"
        f"<td>{escape(signed_money(line['amount'], currency))}</td></tr>"
        for line in lines
    )
    rows += f"<tr><td>Total cost</td><td>{escape(signed_money(total, currency))}</td></tr>"
    return f'<table class="sb-breakdown">{rows}</table>'


def save_profile(client: ApiClient, **fields: Any) -> bool:
    """Save settings; on a dropped connection show the friendly error and return False."""
    try:
        client.put_profile(**fields)
    except httpx.HTTPError:
        st.error(API_DOWN)
        return False
    data_cache.drop(client.base_url, data_cache.OFFERS)  # offer totals follow the discounts held
    return True


SCOPE_LABEL = {"profile": "You", "category": "Category", "product": "Product"}
NOTHING_KEPT = "Nothing yet. What you tell me in chat shows up here."


def section(title: str) -> None:
    st.markdown(f'<div class="sb-section">{title}</div>', unsafe_allow_html=True)


SETTINGS_DRAFT_KEY = "settings_draft"  # the lists as edited but not saved; dropped whenever the API state changes
# The shopper's own lists, in order: (profile key, example shown in the empty field).
OWN_LISTS: tuple[tuple[str, str], ...] = (
    ("bank_providers", "e.g. Revolut"),
    ("memberships", "e.g. PAYBACK, Amazon Prime"),
    ("contracts", "e.g. Telekom mobile"),
)


def agent_mark() -> str:
    return f'<span class="sb-agent-mark" title="Added by Buddy">{mascot.render(MascotState.IDLE, 14)}</span>'


def render_settings(client: ApiClient, model_kind: str = "", save_slot: Any = None) -> None:
    """The Settings tab: only what belongs to the shopper (what they entered, or what the agent added for them),
    grouped under small headings. Shop offers are not listed here; the agent matches these names to them.

    Edits wait in a draft until Save. Save lives in `save_slot` (the bottom block, above the tab bar) when given:
    off until something differs from the stored profile, then primary with "Unsaved changes" next to it."""
    if model_kind == "demo":
        st.caption("Demo: scripted answers on sample data")
    profile = client.get_profile()
    meta = {item["key"]: item for item in client.settings()}
    suggestions = client.setting_suggestions()
    stored = {key: list(profile.get(key) or []) for key, _ in OWN_LISTS}
    draft: dict[str, list[str]] = st.session_state.setdefault(SETTINGS_DRAFT_KEY, {k: list(v) for k, v in stored.items()})
    stored_name = profile.get("display_name") or ""
    section("You")
    name = st.text_input("Your name", value=stored_name, max_chars=40, key="settings-name")
    for key, example in OWN_LISTS:
        render_own_list(client, key, meta[key], example, draft, [s for s in suggestions if s["key"] == key])
    changed = name.strip() != stored_name or draft != stored
    with save_slot if save_slot is not None else st.container():
        with st.container(key="settings-save-row", horizontal=True, vertical_alignment="center"):
            kind: Literal["primary", "secondary"] = "primary" if changed else "secondary"
            if st.button("Save", key="settings-save", type=kind, disabled=not changed):
                if save_profile(client, display_name=name.strip(), **draft):
                    st.session_state.pop(SETTINGS_DRAFT_KEY, None)
                    st.rerun()
            if changed:
                st.caption("Unsaved changes")
    render_memories(client)
    section("App")
    st.caption(f"Country · currency: {profile['country']} · {profile['currency']} (sample catalog)")
    if st.button("Show intro again", key="settings-intro"):
        if save_profile(client, onboarding_seen=False):
            st.rerun()
    render_model_section(client)


def render_own_list(
    client: ApiClient, key: str, meta: dict[str, Any], example: str, draft: dict[str, list[str]],
    suggestions: list[dict[str, Any]],
) -> None:
    """One list: its heading (Buddy's mark when the agent changed it last), Buddy's pending suggestions as faint
    chips with ✓ and ✕, a small field with an example, and the entries as removable chips."""
    mark = agent_mark() if meta.get("source") == "agent" else ""
    st.markdown(f'<div class="sb-section">{escape(meta["label"])}{mark}</div>', unsafe_allow_html=True)
    for suggestion in suggestions:
        with st.container(key=f"settings-suggestion-{suggestion['id']}", horizontal=True, vertical_alignment="center"):
            st.markdown(f'<span class="sb-suggested">{escape(str(suggestion["value"]))}</span>', unsafe_allow_html=True,
                        width="content")
            if st.button("✓", key=f"settings-accept-{suggestion['id']}", help="Add"):
                settings_action(client.accept_suggestion, suggestion["id"])
            if st.button("✕", key=f"settings-dismiss-{suggestion['id']}", help="Not now"):
                settings_action(client.dismiss_suggestion, suggestion["id"])
    field = f"settings-new-{key}"

    def add() -> None:
        entry = " ".join(str(st.session_state.get(field, "")).split())
        if entry and entry.casefold() not in (e.casefold() for e in draft[key]):
            draft[key].append(entry)
        st.session_state[field] = ""

    with st.container(key=f"settings-add-row-{key}", horizontal=True, vertical_alignment="center"):
        st.text_input(meta["label"], key=field, placeholder=example, max_chars=40, label_visibility="collapsed")
        st.button("Add", key=f"settings-add-{key}", on_click=add)
    if draft[key]:
        with st.container(key=f"settings-chips-{key}", horizontal=True):
            for index, entry in enumerate(draft[key]):
                st.button(f"{entry} ✕", key=f"settings-chip-{key}-{index}", help="Remove",
                          on_click=lambda k=key, e=entry: draft[k].remove(e))


def settings_action(call: Any, item_id: int) -> None:
    """Accept or dismiss a suggestion; the draft reloads from the API so both places show the same lists."""
    try:
        call(item_id)
    except httpx.HTTPError:
        st.error(API_DOWN)
        return
    st.session_state.pop(SETTINGS_DRAFT_KEY, None)
    st.rerun()


def render_memories(client: ApiClient) -> None:
    """What the assistant remembers, each with Forget (DELETE /memories). Memory text is untrusted, so escaped."""
    section("What I remember about you")
    try:
        kept = client.memories()
    except httpx.HTTPError:
        st.error(API_DOWN)
        return
    if not kept:
        st.caption(NOTHING_KEPT)
    for item in kept:
        with st.container(key=f"settings-memory-{item['id']}", horizontal=True, vertical_alignment="center"):
            scope = SCOPE_LABEL.get(item["scope"], item["scope"])
            st.markdown(f"{md_escape(item['text'])}  \n:gray[{scope}]", width="stretch")
            if st.button("Forget", key=f"settings-forget-memory-{item['id']}", width="content"):
                try:
                    client.forget_memory(item["id"])
                except httpx.HTTPError:
                    st.error(API_DOWN)
                    return
                st.rerun()


def render_model_section(client: ApiClient) -> None:
    """Developer-only: shown when the API says the panel is on. Only labels are shown."""
    models = client.models()
    if models is None:
        return
    section("Model (developer)")
    active = models["active"]
    st.caption(f"Active: {active['label']}")
    by_label = {c["label"]: c["id"] for c in models["choices"]}
    labels = list(by_label)
    index = labels.index(active["label"]) if active["label"] in labels else 0
    # A new key after each check makes the radio start again at the active model.
    radio_key = f"settings-model-{st.session_state.get('settings-model-round', 0)}"
    picked = st.radio("Model", labels, index=index, key=radio_key, label_visibility="collapsed")
    note = st.session_state.pop("settings-model-note", None)
    if st.button("Check and switch", key="settings-model-switch"):
        try:
            with st.spinner("Checking the model…"):
                status, result = client.switch_model(by_label[picked])
        except httpx.HTTPError:
            st.error(API_DOWN)
            return
        if status == 200:
            note = ("success", f"Switched to {result['active']['label']}.")
        else:
            note = ("error", f"Not switched: {result['reason']}.")
        st.session_state["settings-model-note"] = note
        st.session_state["settings-model-round"] = st.session_state.get("settings-model-round", 0) + 1
        try:
            st.rerun(scope="fragment")  # inside the dialog: keep it open
        except st.errors.StreamlitAPIException:
            st.rerun()  # not in a fragment (the body run on its own)
    if note:
        (st.success if note[0] == "success" else st.error)(note[1])

