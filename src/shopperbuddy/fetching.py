"""The polite fetcher: the only code that sends a request to an outside site.

Every fetching rule of the spec is here. One fetcher lives for one run (robots.txt answers, the
per-host clock, blocked hosts and the fetch count are its state). Nothing calls it on a page
load; a refresh run owns it. The transport, clock and sleep are injected, so tests send nothing.
"""
from __future__ import annotations

import argparse
import ipaddress
import re
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from urllib.parse import urljoin, urlsplit

import httpx

from shopperbuddy.config import TrendSettings, TrendSource
from shopperbuddy.fetch_store import FetchStore

MAX_REDIRECTS = 3
BLOCKING_STATUSES = (403, 429)
REDIRECT_STATUSES = (301, 302, 303, 307, 308)


FAILURE_REASONS = ("timeout", "network_error", "too_large", "robots_unreadable", "bad_url")  # and every `http_<status>`


@dataclass(frozen=True)
class FetchResult:
    """The body, or the reason it was skipped (`terms_not_ok`, `robots_disallow`, `source_skipped`,
    `source_paused`, ..., `http_<status>`). `status` is the last HTTP status seen, if any."""

    body: bytes | None = None
    skip: str | None = None
    status: int | None = None


def _skipped(reason: str, status: int | None = None) -> FetchResult:
    return FetchResult(skip=reason, status=status)


class Robots:
    """robots.txt rules for one user agent, matched the way RFC 9309 says: the group that names the
    agent's product token, else the `*` group; the longest matching pattern wins and Allow wins a tie.
    (The standard library's parser takes the first matching line, so an early `Allow: /` hid every
    later Disallow.)"""

    def __init__(self, text: str, user_agent: str) -> None:
        token = user_agent.split("/")[0].strip().casefold()
        groups: dict[str, list[tuple[bool, str]]] = {}
        agents: list[str] = []
        in_rules = False
        for raw in text.splitlines():
            key, _, value = raw.split("#", 1)[0].partition(":")
            key, value = key.strip().casefold(), value.strip()
            if key == "user-agent":
                if in_rules:
                    agents, in_rules = [], False
                agents.append(value.casefold())
                groups.setdefault(agents[-1], [])
            elif key in ("allow", "disallow") and agents:
                in_rules = True
                if value:  # an empty Disallow allows everything
                    for agent in agents:
                        groups[agent].append((key == "allow", value))
        self._rules = groups.get(token, groups.get("*", []))

    def can_fetch(self, url: str) -> bool:
        parts = urlsplit(url)
        path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
        best: tuple[int, bool] | None = None
        for allow, pattern in self._rules:
            anchored = pattern.endswith("$")
            body = pattern[:-1] if anchored else pattern
            regex = "".join(".*" if c == "*" else re.escape(c) for c in body) + ("$" if anchored else "")
            if re.match(regex, path) and (best is None or (len(pattern), allow) > best):
                best = (len(pattern), allow)
        return best is None or best[1]


class _RunLimit(Exception):
    """The run's request cap is reached."""


def refusal(source: TrendSource, url: str, redirect: bool = False) -> str | None:
    """Why `url` may not be requested for `source`, or None. The host must be the source's own or
    on its `link_hosts`, and never a private, loopback or link-local address, not even a listed one.

    shortcut: a name that resolves to a private address is not caught (no DNS lookup here); add a
    resolver check before a source host is ever chosen from untrusted input.
    """
    try:
        host = (urlsplit(url).hostname or "").lower()
    except ValueError:
        return "bad_url"
    if not host:
        return "bad_url"
    if _private(host):
        return "private_address"
    if host != (urlsplit(source.url).hostname or "").lower() and host not in source.link_hosts:
        return "redirect_host" if redirect else "off_source"
    return None


def _private(host: str) -> bool:
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        # Decimal, octal and hex spellings of an address ("2130706433", "0x7f.1") are not names.
        return re.fullmatch(r"(0x[0-9a-f]+|[0-9]+)(\.(0x[0-9a-f]+|[0-9]+))*", host) is not None
    return (
        address.is_loopback or address.is_private or address.is_link_local or address.is_reserved
        or address.is_unspecified or address.is_multicast
    )


def _is_failure(reason: str) -> bool:
    return reason in FAILURE_REASONS or reason.startswith("http_")


@dataclass
class _SourceRun:
    sent: int = 0
    reused: int = 0
    failures: int = 0
    successes: int = 0
    paused: bool = False
    recorded: bool = False
    last_reason: str | None = None


class PoliteFetcher:
    def __init__(
        self,
        settings: TrendSettings,
        transport: httpx.BaseTransport,
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        store: FetchStore | None = None,
        now_fn: Callable[[], datetime] = lambda: datetime.now(UTC),
        max_redirects: int = MAX_REDIRECTS,
    ) -> None:
        self._s = settings
        self._store = store
        self._now = now_fn
        self._max_redirects = max_redirects
        self._clock = clock
        self._sleep = sleep
        # No cookie jar is kept (see `_request`); redirects are followed by hand.
        self._client = httpx.Client(transport=transport, follow_redirects=False, timeout=settings.timeout_s)
        self._last_request: dict[str, float] = {}
        self._robots: dict[str, Robots | str] = {}  # the rules, or the reason the host is skipped
        self._blocked: set[str] = set()
        self._requests = 0  # every GET sent: robots.txt and redirect hops count
        self._runs: dict[str, _SourceRun] = {}

    @classmethod
    def live(cls, settings: TrendSettings, store: FetchStore) -> PoliteFetcher:
        """The fetcher of a real refresh run: the network transport, the real clocks."""
        return cls(settings, httpx.HTTPTransport(), time.monotonic, time.sleep, store)

    def fetch(self, source: TrendSource, url: str) -> FetchResult:
        if not source.terms_ok:
            return _skipped("terms_not_ok")
        try:
            scheme = urlsplit(url).scheme
        except ValueError:
            return _skipped("bad_url")
        if scheme != "https":
            return _skipped("not_https")
        if (why := refusal(source, url)) is not None:
            return _skipped(why)
        run = self._runs.setdefault(source.id, _SourceRun())
        if self._store is not None and self._store.health(source.id).paused:
            run.paused = True
            return _skipped("source_paused")
        if run.failures >= self._s.failures_per_run:
            return _skipped("source_skipped")
        if self._store is not None:
            kept = self._store.cached(url, self._now(), self._s.body_ttl_hours)
            if kept is not None:  # a reused body sends no request and is not a fetch of the run
                run.reused += 1
                run.successes += 1
                return FetchResult(body=kept, status=200)
        if self._requests >= self._s.max_fetches_per_run:
            return _skipped("run_limit")
        run.sent += 1
        result = self._get(source, url)
        if result.skip is not None:
            if _is_failure(result.skip):
                run.failures += 1
                run.last_reason = result.skip
        else:
            run.successes += 1
            if result.status == 200 and result.body is not None and self._store is not None:
                self._store.keep(url, self._now(), result.body)
        return result

    def _get(self, source: TrendSource, url: str) -> FetchResult:
        redirects = 0
        while True:
            host = urlsplit(url).hostname or ""
            if host in self._blocked:
                return _skipped("host_blocked")
            if not source.ignore_robots and (refused := self._robots_refusal(host, url)) is not None:
                return _skipped(refused)
            try:
                status, headers, body = self._request(host, url)
            except _RunLimit:
                return _skipped("run_limit")
            except httpx.TimeoutException:
                return _skipped("timeout")
            except httpx.InvalidURL:
                return _skipped("bad_url")
            except httpx.HTTPError:
                return _skipped("network_error")
            if body is None:
                return _skipped("too_large", status)
            if status in BLOCKING_STATUSES:
                self._blocked.add(host)
            if status in REDIRECT_STATUSES and "location" in headers:
                if redirects >= self._max_redirects:
                    return _skipped("too_many_redirects", status)
                redirects += 1
                try:
                    url = urljoin(url, headers["location"])
                    if urlsplit(url).scheme != "https":
                        return _skipped("not_https")
                except ValueError:
                    return _skipped("bad_url")
                if (why := refusal(source, url, redirect=True)) is not None:
                    return _skipped(why)
                continue
            if not 200 <= status < 300:
                return _skipped(f"http_{status}", status)
            return FetchResult(body=body, status=status)

    def _request(self, host: str, url: str) -> tuple[int, httpx.Headers, bytes | None]:
        """One GET, after waiting for the host's turn. The body is None when it is over the cap.
        The whole read must end within `timeout_s` (a deadline, not only a per-read timeout)."""
        if self._requests >= self._s.max_fetches_per_run:
            raise _RunLimit
        self._requests += 1
        last = self._last_request.get(host)
        if last is not None and (wait := self._s.min_interval_s - (self._clock() - last)) > 0:
            self._sleep(wait)
        self._last_request[host] = self._clock()
        started = self._clock()
        try:
            with self._client.stream("GET", url, headers={"User-Agent": self._s.user_agent}) as response:
                body = bytearray()
                for chunk in response.iter_bytes():
                    if self._clock() - started > self._s.timeout_s:
                        raise httpx.ReadTimeout("deadline")
                    body.extend(chunk)
                    if len(body) > self._s.max_body_bytes:
                        return response.status_code, response.headers, None
                return response.status_code, response.headers, bytes(body)
        finally:
            self._client.cookies.clear()  # a Set-Cookie is dropped: no request carries a Cookie

    def _robots_refusal(self, host: str, url: str) -> str | None:
        if host not in self._robots:
            self._robots[host] = self._read_robots(host)
        rules = self._robots[host]
        if isinstance(rules, str):
            return rules
        return None if rules.can_fetch(url) else "robots_disallow"

    def _read_robots(self, host: str) -> Robots | str:
        url = f"https://{host}/robots.txt"
        if self._store is not None and (kept := self._store.cached(url, self._now(), self._s.robots_ttl_hours)):
            return Robots(kept.decode("utf-8", errors="replace"), self._s.user_agent)
        try:
            status, _, body = self._request(host, url)
        except _RunLimit:
            return "run_limit"
        except (httpx.HTTPError, httpx.InvalidURL):
            return "robots_unreadable"
        if status == 404:
            return Robots("", self._s.user_agent)  # no robots.txt: everything is allowed
        if status != 200 or body is None:
            return "robots_unreadable"
        if self._store is not None:
            self._store.keep(url, self._now(), body)
        return Robots(body.decode("utf-8", errors="replace"), self._s.user_agent)

    def finish_run(self) -> None:
        """Record each source's run in its health row: good when something was read and the source
        was not skipped, failed otherwise. A paused source is left as it is."""
        if self._store is None:
            return
        for source_id, run in self._runs.items():
            if run.paused or run.recorded:
                continue
            run.recorded = True
            skipped = run.failures >= self._s.failures_per_run
            ok = run.successes > 0 and not skipped
            reason = "source_skipped" if skipped else run.last_reason or "nothing_fetched"
            self._store.record_run(source_id, ok, reason, self._s.failed_runs_to_pause)

    def report(self) -> dict[str, dict[str, object]]:
        """Per source: fetches sent, bodies reused, failures and whether it is paused."""
        return {
            i: {"sent": r.sent, "reused": r.reused, "failures": r.failures, "paused": r.paused}
            for i, r in self._runs.items()
        }


def probe(url: str, trends: TrendSettings, transport: httpx.BaseTransport, send: bool) -> tuple[int, list[str]]:
    """What a possible source exposes: the robots.txt verdict, the HTTP status and the structured
    price fields. At most two requests (robots.txt and the address), no redirect followed, nothing
    stored. It needs no `terms_ok` (it helps the owner decide), so without `send` it only says what
    it would request. Returns the exit code and the lines to print."""
    from shopperbuddy.trend_feeds import feed_price_fields
    from shopperbuddy.trend_pages import offer_fields

    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return 1, ["refused: only public https addresses are probed"]
    if not send:
        return 0, [
            f"dry run: would request https://{parts.hostname}/robots.txt and {url}",
            "add --send to send these two requests",
        ]
    fetcher = PoliteFetcher(trends, transport, time.monotonic, time.sleep, max_redirects=0)
    source = TrendSource("probe", "page", url, "", Decimal(0), terms_ok=True)
    result = fetcher.fetch(source, url)
    if result.skip in ("private_address", "off_source", "bad_url", "not_https"):
        return 1, [f"refused: {result.skip}"]
    verdicts = {"robots_disallow": "disallowed", "robots_unreadable": "unreadable"}
    lines = [f"robots: {verdicts.get(result.skip or '', 'allowed')} (user agent {trends.user_agent})"]
    if result.skip in verdicts:
        return 0, lines
    lines.append(f"status: {result.status if result.status is not None else result.skip}")
    if result.body is None:
        return 0, lines
    text = result.body.decode("utf-8", errors="replace")
    try:
        is_feed = text.lstrip().startswith(("<?xml", "<rss", "<feed"))
        fields = feed_price_fields(result.body) if is_feed else offer_fields(text)
    except ValueError:
        fields = []
    lines.append(f"price fields: {', '.join(fields) if fields else 'none'}")
    return 0, lines


def main(
    argv: Sequence[str] | None = None,
    app_path: Path | None = None,
    trends: TrendSettings | None = None,
    transport: httpx.BaseTransport | None = None,
) -> int:
    parser = argparse.ArgumentParser(prog="python -m shopperbuddy.fetching")
    commands = parser.add_subparsers(dest="command", required=True)
    resume = commands.add_parser("resume", help="turn a paused source back on")
    resume.add_argument("source_id")
    check = commands.add_parser("probe", help="show what an address exposes before it is added")
    check.add_argument("url")
    check.add_argument("--send", action="store_true", help="send the two requests (dry run without it)")
    args = parser.parse_args(argv)
    if app_path is None or trends is None:
        from shopperbuddy.config import load_settings

        settings = load_settings()
        app_path, trends = app_path or settings.app_path, trends or settings.trends
    if args.command == "resume":
        known = FetchStore(app_path).resume(args.source_id) or any(s.id == args.source_id for s in trends.sources)
        if not known:
            print(f"unknown source id: {args.source_id}", file=sys.stderr)
            return 1
        print(f"source {args.source_id} resumed")
        return 0
    code, lines = probe(args.url, trends, transport or httpx.HTTPTransport(), args.send)
    print("\n".join(lines))
    return code


if __name__ == "__main__":
    sys.exit(main())
