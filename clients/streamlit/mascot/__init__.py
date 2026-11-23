"""Buddy, the ShopperBuddy mascot: one enum in, drawing out.

`MascotState` is the only input. This package owns everything else: the SVG
(`buddy.svg`), the parts and per-state classes (`buddy.css`), timings,
one-shot versus loop rules (`controller.js`), reduced motion and labels.
Callers pass a state; they never touch classes, timers or SVG. The package
knows nothing about the API or its stream.
"""

from __future__ import annotations

import html
import json
import re
from enum import StrEnum
from functools import cache
from pathlib import Path
from urllib.parse import quote

_DIR = Path(__file__).resolve().parent
# Generated from design/tokens.json by scripts/build_theme.py; read for the data-URI copy.
_THEME = _DIR.parent / "theme.css"


class MascotState(StrEnum):
    """What Buddy shows. Values are the CSS state ids (`.buddy--<value>`)."""

    GREET = "greet"
    IDLE = "idle"
    SLEEP = "sleep"
    LISTENING = "listening"
    THINKING = "thinking"
    SEARCHING = "searching"
    TALKING = "talking"
    ASKING = "asking"
    COMPARING = "comparing"
    OVER_BUDGET = "overbudget"
    FOUND_DEAL = "deal"
    SAVED = "saved"
    CELEBRATE = "celebrate"
    OOPS = "oops"


LABELS: dict[MascotState, str] = {
    MascotState.GREET: "Buddy says hi",
    MascotState.IDLE: "Buddy is waiting",
    MascotState.SLEEP: "Buddy is asleep",
    MascotState.LISTENING: "Buddy is listening",
    MascotState.THINKING: "Buddy is thinking",
    MascotState.SEARCHING: "Buddy is searching the shops",
    MascotState.TALKING: "Buddy is answering",
    MascotState.ASKING: "Buddy has a question",
    MascotState.COMPARING: "Buddy is comparing options",
    MascotState.OVER_BUDGET: "Buddy is surprised by the price",
    MascotState.FOUND_DEAL: "Buddy found a deal",
    MascotState.SAVED: "Buddy is proud of your saving",
    MascotState.CELEBRATE: "Buddy is celebrating a big saving",
    MascotState.OOPS: "Buddy could not find it",
}

# One-shot states play once for this long, then the current looping state comes back.
ONE_SHOT_MS: dict[MascotState, int] = {
    MascotState.GREET: 2400,
    MascotState.COMPARING: 3600,
    MascotState.OVER_BUDGET: 1800,
    MascotState.FOUND_DEAL: 2200,
    MascotState.SAVED: 2600,
    MascotState.CELEBRATE: 3200,
}
SEARCH_AFTER_MS = 1200  # Thinking with no news turns into Searching
SLEEP_AFTER_MS = 60000  # Idle with no input turns into Sleep

# Room around the 100x100 drawing for props above the head (hats, Z's, "?"),
# which an <img> would clip; inline copies overflow visibly instead.
_IMAGE_VIEWBOX = "-10 -16 120 120"


def coerce(value: object) -> MascotState:
    """The state for `value`; anything unknown falls back to IDLE."""
    try:
        return MascotState(str(value))
    except ValueError:
        return MascotState.IDLE


@cache
def _asset(name: str) -> str:
    return (_DIR / name).read_text(encoding="utf-8")


def _one_line(svg: str) -> str:
    return re.sub(r">\s+<", "><", svg).replace("\n", " ").strip()


def _draw(state: MascotState, *, decorative: bool, badge: str, extra: str = "") -> str:
    svg = _asset("buddy.svg")
    svg = svg.replace('class="buddy buddy--idle"', f'class="buddy buddy--{state.value}"', 1)
    if decorative:
        svg = svg.replace(' role="img" aria-label="Buddy is waiting"', ' aria-hidden="true"', 1)
    else:
        svg = svg.replace('aria-label="Buddy is waiting"', f'aria-label="{LABELS[state]}"', 1)
    if extra:
        svg = svg.replace("<svg ", f"<svg {extra} ", 1)
    svg = re.sub(
        r'(<text class="buddy-plus-text"[^>]*>)</text>',
        lambda m: m.group(1) + html.escape(badge) + "</text>",
        svg,
        count=1,
    )
    return _one_line(svg)


def render(
    state: MascotState | str, size: int, *, live: bool = False, decorative: bool = False, badge: str = ""
) -> str:
    """Inline SVG for `st.markdown` (one line). `live` lets the page runtime drive it."""
    extra = f'width="{int(size)}" height="{int(size)}"' + (' data-buddy-live=""' if live else "")
    return _draw(coerce(state), decorative=decorative, badge=badge, extra=extra)


def page_css() -> str:
    """The mascot CSS for the page; colours come from theme.css (`--sb-mascot-*`, `--sb-fg`)."""
    return _asset("buddy.css")


@cache
def _image_vars() -> str:
    """Literal colour values for an <img> copy, which cannot see the page's variables."""
    theme = _THEME.read_text(encoding="utf-8")
    light, dark = theme.split("@media (prefers-color-scheme: dark)", 1)
    mascot = re.findall(r"(--sb-mascot-[a-z-]+:\s*#[0-9a-fA-F]+);", light)
    fg_light = re.search(r"--sb-fg:\s*(#[0-9a-fA-F]+);", light)
    fg_dark = re.search(r"--sb-fg:\s*(#[0-9a-fA-F]+);", dark)
    if not mascot or fg_light is None or fg_dark is None:
        raise RuntimeError("theme.css lacks mascot colours: run scripts/build_theme.py")
    return (
        f".buddy{{{';'.join(mascot)};--sb-fg:{fg_light.group(1)}}}"
        f"@media (prefers-color-scheme: dark){{.buddy{{--sb-fg:{fg_dark.group(1)}}}}}"
    )


def _script_json(value: object) -> str:
    # No raw "<" inside inline scripts: "</" would end the script early, and the page's
    # sanitizer drops a script whose text holds "<" before a letter. JSON reads < as "<".
    return json.dumps(value, ensure_ascii=False).replace("<", "\\u003c")


def runtime_html(rest: MascotState | str) -> str:
    """The page runtime, for `st.html(..., unsafe_allow_javascript=True)` once per run.

    It installs once per page (reruns keep it): opening the app plays Greet once,
    then settles into `rest` (a looping state; a one-shot or unknown value rests in Idle).
    Only this package's own asset and enum values go into the script.
    """
    resting = coerce(rest)
    if resting in ONE_SHOT_MS:
        resting = MascotState.IDLE
    opening = [resting.value, MascotState.GREET.value]
    config = {
        "labels": {s.value: LABELS[s] for s in MascotState},
        "oneShotMs": {s.value: ms for s, ms in ONE_SHOT_MS.items()},
        "searchAfterMs": SEARCH_AFTER_MS,
        "sleepAfterMs": SLEEP_AFTER_MS,
    }
    return (
        f"<script>{_asset('controller.js')}\n"
        "if (!window.__buddy) {"
        f" BuddyMascot.install(window, {_script_json(config)})"
        f".set({_script_json(opening)}); }}</script>"
    )


def feed_html(turn: int, states: list[MascotState] | list[str], badge: str = "") -> str:
    """Tell the page runtime every state of turn `turn` so far, oldest first.

    The page may render only the last of several quick updates, so each feed repeats
    the turn; the runtime plays only the states it has not played yet.
    """
    names = [coerce(s).value for s in states]
    return (
        f"<script>window.__buddy && window.__buddy.feed("
        f"{int(turn)}, {_script_json(names)}, {_script_json(badge)});</script>"
    )


def data_uri(state: MascotState | str, badge: str = "", *, live: bool = False) -> str:
    """A self-contained animated SVG as a data URI, for `st.chat_message(avatar=...)`.

    `live` marks the avatar of the reply being streamed: only that one follows the page
    runtime; every other avatar keeps the state its reply ended in.
    """
    extra = 'data-buddy-live=""' if live else ""
    svg = _draw(coerce(state), decorative=True, badge=badge, extra=extra)
    svg = svg.replace('viewBox="0 0 100 100"', f'viewBox="{_IMAGE_VIEWBOX}"', 1)
    # CDATA: the image is parsed as XML, where a stray "<" or "&" in CSS would break it.
    style = f"<style><![CDATA[{_image_vars()}{_one_line(page_css())}]]></style>"
    svg = re.sub(r"(<svg [^>]*>)", lambda m: m.group(1) + style, svg, count=1)
    return "data:image/svg+xml;utf8," + quote(svg, safe="")
