"""Settings dialog and the breakdown table. Bodies are plain functions; `st.dialog` only wraps them.

Catalog text is untrusted: everything put into HTML goes through html.escape.
"""

from __future__ import annotations

from html import escape
from typing import Any

import httpx
import streamlit as st
from api_client import API_DOWN, ApiClient
from cards_view import money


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
    return True


def render_settings(client: ApiClient, model_kind: str = "") -> None:
    if model_kind == "demo":
        st.caption("Demo: scripted answers on sample data")
    profile = client.get_profile()
    benefits = {b["id"]: b for b in profile["available_benefits"]}
    held = [i for i in profile["held_benefit_ids"] if i in benefits]
    name = st.text_input(
        "Your name", value=profile.get("display_name") or "", max_chars=40, key="settings-name"
    )
    st.markdown("**Remembered discounts**")
    if not held:
        st.caption("None yet.")
    for benefit_id in held:
        name = benefits[benefit_id]["name"]
        if st.button(f"Forget {name}", key=f"settings-forget-{benefit_id}"):
            remaining = [i for i in held if i != benefit_id]
            if save_profile(
                client, held_benefit_ids=remaining, benefits_answered=bool(remaining)
            ):
                st.rerun()

    st.markdown("**Add a discount**")
    added = [
        benefit_id
        for benefit_id, benefit in benefits.items()
        if benefit_id not in held
        and st.checkbox(benefit["name"], key=f"settings-add-{benefit_id}")
    ]
    if st.button("Show intro again", key="settings-intro"):
        if save_profile(client, onboarding_seen=False):
            st.rerun()
    st.caption(f"Country · currency: {profile['country']} · {profile['currency']} (sample catalog)")
    if st.button("Save", key="settings-save", type="primary"):
        chosen = held + added
        # Holding a discount answers the quick question; saving none leaves the answer as it was.
        answered = {"benefits_answered": True} if chosen else {}
        if save_profile(client, held_benefit_ids=chosen, display_name=name.strip(), **answered):
            st.rerun()
    render_model_section(client)


def render_model_section(client: ApiClient) -> None:
    """Developer-only: shown when the API says the panel is on. Only labels are shown."""
    models = client.models()
    if models is None:
        return
    st.divider()
    st.markdown("**Model (developer)**")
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


@st.dialog("Settings")
def settings_dialog(client: ApiClient, model_kind: str = "") -> None:
    render_settings(client, model_kind)
