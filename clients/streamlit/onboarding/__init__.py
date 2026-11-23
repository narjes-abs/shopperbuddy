"""Onboarding: three short slides shown once, before Home (UX 15).

The slides are drawn as HTML with drawn card shapes (no numbers, no product photos).
`carousel.js` moves them; `onboarding.css` styles them. Each slide holds an empty
`sb-mascot-slot` for Buddy's badge (MVP 16): `mascot.render(state, size)` and nothing more,
so this module never touches Buddy's classes, timers or SVG.
Benefit names come from the API and are untrusted: everything goes through html.escape.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from functools import cache
from html import escape
from pathlib import Path
from typing import TYPE_CHECKING

import mascot
import streamlit as st
from mascot import MascotState

if TYPE_CHECKING:
    from api_client import ApiClient

_DIR = Path(__file__).resolve().parent


@dataclass(frozen=True)
class Slide:
    """A headline `before` + pill + `after`, one line of text and the picture it draws."""

    before: str
    pill: str
    after: str
    line: str
    picture: str


SLIDES: tuple[Slide, ...] = (
    Slide(
        "Know the real ", "total", "",
        "Price, delivery and your own discounts, added up for every shop.",
        "deal",
    ),
    Slide(
        "Choose without the ", "stress", "",
        "Say what you need. Get a short list that fits, with the best pick marked.",
        "compare",
    ),
    Slide(
        "Tell me ", "once", "",
        "I remember your discounts and ask only when it changes your total.",
        "discounts",
    ),
)
MAX_NAME = 40  # the API refuses longer names
BADGE_STATES = (MascotState.FOUND_DEAL, MascotState.COMPARING, MascotState.ASKING)  # one per slide
BADGE_SIZE = 56
POSITIONS = ("first", "second", "third")


@cache
def _asset(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")


def css() -> str:
    return _asset("onboarding.css")


def _bar(width: str, extra: str = "") -> str:
    return f'<span class="sb-onb__bar {extra}" style="width:{width}"></span>'


def _picture(kind: str, benefit_names: Sequence[str]) -> str:
    """The drawn shapes: bars stand in for text and numbers, so nothing here can age or lie."""
    if kind == "deal":
        return (
            '<div class="sb-onb__card sb-onb__card--deal">'
            f"{_bar('55%')}{_bar('34%', 'sb-onb__bar--big')}"
            f'<span class="sb-onb__rule"></span>{_bar('70%')}{_bar('48%')}'
            '<span class="sb-onb__btn"></span></div>'
        )
    if kind == "compare":
        card = (
            '<div class="sb-onb__card sb-onb__card--tile{mark}">{label}'
            '<span class="sb-onb__thumb"></span>' + _bar("70%") + _bar("40%", "sb-onb__bar--big") + "</div>"
        )
        best = '<span class="sb-onb__mark">Best fit</span>'
        return (
            '<div class="sb-onb__pair">'
            + card.replace("{mark}", " sb-onb__card--best").replace("{label}", best)
            + card.replace("{mark}", "").replace("{label}", "")
            + "</div>"
        )
    chips = "".join(f'<span class="sb-onb__chip">{escape(name)}</span>' for name in benefit_names)
    return f'<div class="sb-onb__chips">{chips}</div>'


def slides_html(benefit_names: Sequence[str]) -> str:
    """The carousel: slides in a track, then the page dots. Names fill slide 3's chips."""
    slides = []
    for number, slide in enumerate(SLIDES):
        slides.append(
            f'<section class="sb-onb__slide" aria-roledescription="slide" '
            f'aria-label="{POSITIONS[number]} slide">'
            f'<div class="sb-mascot-slot">{mascot.render(BADGE_STATES[number], BADGE_SIZE)}</div>'
            f'<div class="sb-onb__pic">{_picture(slide.picture, benefit_names)}</div>'
            f"<h2>{escape(slide.before)}"
            f'<span class="sb-onb__pill">{escape(slide.pill)}</span>{escape(slide.after)}</h2>'
            f"<p>{escape(slide.line)}</p></section>"
        )
    dots = "".join(
        f'<button type="button" class="sb-onb__dot" aria-label="Show the {POSITIONS[i]} slide"></button>'
        for i in range(len(SLIDES))
    )
    return (
        '<div class="sb-onb" data-sb-carousel tabindex="0" aria-roledescription="carousel" '
        'aria-label="What ShopperBuddy does">'
        f'<div class="sb-onb__viewport"><div class="sb-onb__track">{"".join(slides)}</div></div>'
        f'<div class="sb-onb__dots">{dots}</div></div>'
    )


def script_html() -> str:
    """`carousel.js` for `st.html(..., unsafe_allow_javascript=True)`; it mounts itself."""
    return f"<script>{_asset('carousel.js')}</script>"


def render_onboarding(client: ApiClient, benefit_names: Sequence[str]) -> None:
    """The slides, then (fixed at the bottom) the optional name and Get started."""
    from dialogs import save_profile  # imported late: dialogs pulls in the card views

    # st.markdown, not st.html: the html sanitizer strips Buddy's inline SVG.
    st.markdown(slides_html(benefit_names), unsafe_allow_html=True)
    st.html(script_html(), unsafe_allow_javascript=True)
    with st.bottom:
        name = st.text_input("What should I call you? (optional)", max_chars=MAX_NAME, key="onboarding-name")
        started = st.button("Get started", key="onboarding-start", type="primary", width="stretch")
    if started:
        fields: dict[str, object] = {"onboarding_seen": True}
        cleaned = "".join(ch for ch in name if ch.isprintable()).strip()
        if cleaned:
            fields["display_name"] = cleaned
        if save_profile(client, **fields):
            st.rerun()
