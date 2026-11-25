"""UX 17a (seam 6): the polite fetcher. Every test uses httpx.MockTransport; none touches the network."""

from __future__ import annotations

from collections.abc import Mapping
from decimal import Decimal
from pathlib import Path

import httpx
import pytest
from test_config import TOML, write_config

from shopperbuddy.config import TrendSettings, TrendSource, load_settings
from shopperbuddy.fetching import PoliteFetcher, Robots

UA = "TestAgent/1.0 (+https://example.com/x)"
SRC = TrendSource(id="s", kind="page", url="https://shop.test/deals", country="DE", trust=Decimal("0.6"),
                  terms_ok=True, link_hosts=("shop.test", "cdn.test"))


class Rig:
    """A fetcher over a scripted transport; `seen` holds every request, `sleeps` every wait."""

    def __init__(self, routes: Mapping[str, httpx.Response | Exception] | None = None, **changes: object) -> None:
        self.routes = routes or {}
        self.seen: list[httpx.Request] = []
        self.sleeps: list[float] = []
        self.now = 1000.0
        settings = TrendSettings(user_agent=UA, **changes)  # type: ignore[arg-type]
        self.fetcher = PoliteFetcher(settings, httpx.MockTransport(self.handle), lambda: self.now, self.sleeps.append)

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.seen.append(request)
        found = self.routes.get(str(request.url))
        if found is None:
            return httpx.Response(404) if request.url.path == "/robots.txt" else httpx.Response(200, text="ok")
        if isinstance(found, Exception):
            raise found
        return found

    def urls(self) -> list[str]:
        return [str(r.url) for r in self.seen]


def test_terms_not_ok_returns_without_a_request() -> None:
    rig = Rig()
    result = rig.fetcher.fetch(TrendSource(id="s", kind="page", url="https://shop.test/", country="DE", trust=Decimal(1)), "https://shop.test/")
    assert result.skip == "terms_not_ok" and rig.seen == []


def test_robots_disallow_and_allow() -> None:
    rig = Rig({"https://shop.test/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /deals\n")})
    assert rig.fetcher.fetch(SRC, "https://shop.test/deals/x").skip == "robots_disallow"
    other = rig.fetcher.fetch(SRC, "https://shop.test/other")
    assert other.skip is None and other.body == b"ok"
    assert rig.urls().count("https://shop.test/robots.txt") == 1  # once per host per run


MADE_UP_ROBOTS = """User-agent: *
Allow: /
Disallow: /search
Disallow: /*?sortBy=*
Allow: /search/help$

User-agent: OtherBot
User-agent: ShopperBuddy
Disallow: /private
"""


def test_robots_longest_match_wins_over_an_early_allow_all() -> None:
    everyone = Robots(MADE_UP_ROBOTS, "SomeAgent/1.0")
    assert [everyone.can_fetch(f"https://shop.test{p}") for p in ("/rss/x", "/search?q=a", "/a?sortBy=new", "/search/help")] == [
        True, False, False, True,
    ]
    own = Robots(MADE_UP_ROBOTS, "ShopperBuddy/0.1 (+https://example.com)")  # its own group replaces `*`
    assert own.can_fetch("https://shop.test/search?q=a") and not own.can_fetch("https://shop.test/private/x")


def test_the_owner_switch_fetches_a_path_robots_disallows() -> None:
    rig = Rig({"https://shop.test/robots.txt": httpx.Response(200, text="User-agent: *\nDisallow: /deals\n")})
    switched = TrendSource("s2", "page", "https://shop.test/deals", "DE", Decimal("0.6"), terms_ok=True, ignore_robots=True)
    assert rig.fetcher.fetch(switched, "https://shop.test/deals/x").body == b"ok"
    assert rig.fetcher.fetch(SRC, "https://shop.test/deals/x").skip == "robots_disallow"


def test_robots_404_allows() -> None:
    assert Rig().fetcher.fetch(SRC, "https://shop.test/deals").skip is None


def test_robots_500_blocks_every_url_of_the_host() -> None:
    rig = Rig({"https://shop.test/robots.txt": httpx.Response(500)})
    assert [rig.fetcher.fetch(SRC, f"https://shop.test/{p}").skip for p in ("a", "b")] == ["robots_unreadable"] * 2
    assert rig.urls() == ["https://shop.test/robots.txt"]


def test_http_url_is_refused_without_a_request() -> None:
    rig = Rig()
    assert rig.fetcher.fetch(SRC, "http://shop.test/deals").skip == "not_https" and rig.seen == []


def redirect(to: str) -> httpx.Response:
    return httpx.Response(302, headers={"Location": to})


def test_redirect_to_a_link_host_is_followed_and_to_another_host_is_not() -> None:
    rig = Rig({"https://shop.test/a": redirect("https://cdn.test/b"), "https://shop.test/c": redirect("https://evil.test/d")})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").body == b"ok"
    assert rig.fetcher.fetch(SRC, "https://shop.test/c").skip == "redirect_host"
    assert "https://evil.test/d" not in rig.urls() and "https://evil.test/robots.txt" not in rig.urls()


def test_three_redirects_are_followed_and_a_fourth_is_too_many() -> None:
    chain = {f"https://shop.test/{i}": redirect(f"https://shop.test/{i + 1}") for i in range(10)}
    assert Rig(chain).fetcher.fetch(SRC, "https://shop.test/2").skip == "too_many_redirects"  # 2,3,4 then 5: 4th
    assert Rig({**chain, "https://shop.test/3": httpx.Response(200, text="end")}).fetcher.fetch(SRC, "https://shop.test/0").body == b"end"


def test_a_cookie_is_dropped_and_every_request_is_get_with_the_configured_agent() -> None:
    rig = Rig({"https://shop.test/a": httpx.Response(200, text="x", headers={"Set-Cookie": "id=1"})})
    rig.fetcher.fetch(SRC, "https://shop.test/a")
    rig.fetcher.fetch(SRC, "https://shop.test/b")
    assert len(rig.seen) == 3
    assert all("cookie" not in r.headers for r in rig.seen)
    assert {r.method for r in rig.seen} == {"GET"} and {r.headers["user-agent"] for r in rig.seen} == {UA}


def test_one_request_per_two_seconds_per_host() -> None:
    rig = Rig()
    rig.fetcher.fetch(SRC, "https://shop.test/a")
    assert rig.sleeps == [2.0]  # robots.txt, then the page
    rig.fetcher.fetch(SRC, "https://shop.test/b")
    assert rig.sleeps == [2.0, 2.0]


def test_a_second_host_does_not_wait_for_the_first() -> None:
    rig = Rig()
    other = TrendSource(id="o", kind="page", url="https://other.test/", country="DE", trust=Decimal(1), terms_ok=True, link_hosts=("other.test",))
    rig.fetcher.fetch(SRC, "https://shop.test/a")
    rig.fetcher.fetch(other, "https://other.test/a")
    assert rig.sleeps == [2.0, 2.0]  # one wait inside each host, none between the hosts


def test_no_wait_when_two_seconds_have_passed() -> None:
    rig = Rig()
    rig.fetcher.fetch(SRC, "https://shop.test/a")
    rig.now += 2.0
    rig.fetcher.fetch(SRC, "https://shop.test/b")
    assert rig.sleeps == [2.0]
    rig.now += 1.5
    rig.fetcher.fetch(SRC, "https://shop.test/c")
    assert rig.sleeps == [2.0, 0.5]


@pytest.mark.parametrize("status", [429, 403])
def test_a_blocking_status_leaves_the_host_alone_for_the_run(status: int) -> None:
    rig = Rig({"https://shop.test/a": httpx.Response(status)})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip == f"http_{status}"
    before = len(rig.seen)
    assert rig.fetcher.fetch(SRC, "https://shop.test/b").skip == "host_blocked"
    assert len(rig.seen) == before


def test_other_statuses_are_reported_and_do_not_block() -> None:
    rig = Rig({"https://shop.test/a": httpx.Response(500)})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip == "http_500"
    assert rig.fetcher.fetch(SRC, "https://shop.test/b").skip is None


@pytest.mark.parametrize(("size", "skip"), [(1048576, None), (1048577, "too_large")])
def test_body_size_edge(size: int, skip: str | None) -> None:
    rig = Rig({"https://shop.test/a": httpx.Response(200, content=b"x" * size)})
    result = rig.fetcher.fetch(SRC, "https://shop.test/a")
    assert result.skip == skip and (result.body is None) == (skip is not None)


def test_sixty_requests_pass_and_the_61st_is_run_limit() -> None:
    rig = Rig()  # robots.txt is one of the 60 requests, so 59 pages pass
    results = [rig.fetcher.fetch(SRC, f"https://shop.test/{i}").skip for i in range(60)]
    assert results[:59] == [None] * 59 and results[59] == "run_limit"
    assert len(rig.seen) == 60


def test_a_timeout_is_reported() -> None:
    rig = Rig({"https://shop.test/a": httpx.ReadTimeout("slow")})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip == "timeout"


def test_settings_defaults_and_empty_sources(tmp_path: Path) -> None:
    t = load_settings(write_config(tmp_path), env={}).trends
    assert (t.min_interval_s, t.timeout_s, t.max_body_bytes, t.max_fetches_per_run) == (2.0, 10.0, 1048576, 60)
    assert t.user_agent.startswith("ShopperBuddy/") and t.sources == ()


def test_a_source_without_terms_ok_loads_with_false(tmp_path: Path) -> None:
    text = TOML + '\n[[trends.sources]]\nid = "a"\nkind = "feed"\nurl = "https://a.test/f"\ncountry = "DE"\ntrust = "0.6"\nlink_hosts = ["a.test"]\n'
    (source,) = load_settings(write_config(tmp_path, text), env={}).trends.sources
    assert (source.terms_ok, source.images_ok, source.link_hosts) == (False, False, ("a.test",))


def test_shipped_config_lists_only_the_owner_approved_source() -> None:
    sources = load_settings(Path("config/shopperbuddy.toml"), env={}).trends.sources
    assert [s.id for s in sources if s.terms_ok] == ["mydealz-hot"] and len(sources) == 1


def test_bad_source_names_the_key(tmp_path: Path) -> None:
    text = TOML + '\n[[trends.sources]]\nid = "a"\nkind = "rss"\nurl = "https://a.test/f"\ncountry = "DE"\ntrust = "0.6"\n'
    with pytest.raises(ValueError, match="trends.sources"):
        load_settings(write_config(tmp_path, text), env={})


@pytest.mark.parametrize("source_id", ["deals.example", "a" * 81, "a b", "a:b", ""])
def test_a_source_id_that_cannot_be_a_card_id_names_the_setting(tmp_path: Path, source_id: str) -> None:
    text = TOML + f'\n[[trends.sources]]\nid = "{source_id}"\nkind = "feed"\nurl = "https://a.test/f"\ncountry = "DE"\ntrust = "0.6"\n'
    with pytest.raises(ValueError, match="trends.sources.*id"):
        load_settings(write_config(tmp_path, text), env={})


def test_a_source_id_of_80_letters_digits_dash_underscore_is_accepted(tmp_path: Path) -> None:
    sid = "a1_-" * 20
    text = TOML + f'\n[[trends.sources]]\nid = "{sid}"\nkind = "feed"\nurl = "https://a.test/f"\ncountry = "DE"\ntrust = "0.6"\n'
    (source,) = load_settings(write_config(tmp_path, text), env={}).trends.sources
    assert source.id == sid


def test_only_fetching_imports_httpx_and_the_api_does_not_import_fetching() -> None:
    import re

    src = Path("src/shopperbuddy")
    users = {p.name for p in src.glob("*.py") if re.search(r"^\s*(import httpx|from httpx)", p.read_text(), re.M)}
    assert users == {"fetching.py"}
    assert "fetching" not in (src / "api.py").read_text()


@pytest.mark.parametrize("url", [
    "https://127.0.0.1/admin", "https://localhost/admin", "https://10.0.0.5/", "https://169.254.169.254/latest",
    "https://192.168.1.1/", "https://[::1]/", "https://2130706433/", "https://elsewhere.test/page",
])
def test_a_url_off_the_source_or_to_a_private_address_is_refused_without_a_request(url: str) -> None:
    rig = Rig()
    result = rig.fetcher.fetch(SRC, url)
    assert result.body is None and result.skip in ("off_source", "private_address")
    assert rig.seen == []


@pytest.mark.parametrize("host", ["127.0.0.1", "localhost", "10.1.2.3", "169.254.1.1"])
def test_a_private_host_is_refused_even_when_it_is_listed(host: str) -> None:
    listed = TrendSource(id="s", kind="page", url=f"https://{host}/", country="DE", trust=Decimal(1), terms_ok=True,
                         link_hosts=(host, "shop.test"))
    rig = Rig()
    assert rig.fetcher.fetch(listed, f"https://{host}/x").skip == "private_address"
    assert rig.seen == []


@pytest.mark.parametrize("target", ["https://127.0.0.1/admin", "https://localhost/", "https://10.0.0.5/",
                                    "https://169.254.169.254/", "https://elsewhere.test/"])
def test_a_redirect_to_a_private_or_unlisted_host_is_refused(target: str) -> None:
    rig = Rig({"https://shop.test/a": redirect(target)})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip in ("redirect_host", "private_address")
    assert all(r.url.host in ("shop.test",) for r in rig.seen)


def test_the_source_own_host_and_a_listed_host_are_fetched() -> None:
    rig = Rig()
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip is None
    assert rig.fetcher.fetch(SRC, "https://cdn.test/b").skip is None


def test_a_bad_url_is_reported_and_never_raises() -> None:
    rig = Rig({"https://shop.test/a": redirect("https://[bad/")})
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip == "bad_url"
    assert rig.fetcher.fetch(SRC, "https://[bad/").skip == "bad_url"
    assert rig.fetcher.fetch(SRC, "https://shop.test/\x00").skip == "bad_url"


def test_robots_reads_and_redirect_hops_count_toward_the_run_cap() -> None:
    rig = Rig({"https://shop.test/a": redirect("https://shop.test/b")}, max_fetches_per_run=3)
    assert rig.fetcher.fetch(SRC, "https://shop.test/a").skip is None  # robots, a, b: 3 requests
    assert rig.fetcher.fetch(SRC, "https://shop.test/c").skip == "run_limit"
    assert len(rig.seen) == 3


def test_a_slow_body_hits_the_deadline_not_just_the_read_timeout() -> None:
    ticks = iter(range(0, 1000, 6))  # the clock moves 6 s on every reading
    chunks = [b"x"] * 5
    transport = httpx.MockTransport(
        lambda r: httpx.Response(404) if r.url.path == "/robots.txt" else httpx.Response(200, content=iter(chunks))
    )
    fetcher = PoliteFetcher(TrendSettings(user_agent=UA, min_interval_s=0, timeout_s=10.0), transport,
                            lambda: float(next(ticks)), lambda s: None)
    assert fetcher.fetch(SRC, "https://shop.test/a").skip == "timeout"
