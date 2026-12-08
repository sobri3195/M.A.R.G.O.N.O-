import asyncio
import hashlib
from datetime import UTC, datetime, timedelta

import httpx
import pytest

from margono.matcher import Match, classify
from margono.platforms import GRAVATAR, REGISTRY
from margono.probes import Candidate, ProbeClient, ProbeUnavailable, PublicTransport, candidates_for, retry_time


class Gate:
    def __init__(self):
        self.grants = []
        self.deferrals = []

    async def acquire(self, platform, guard, crawl_delay=0):
        await guard()
        self.grants.append((platform.host, crawl_delay))

    async def defer(self, host, until):
        self.deferrals.append((host, until))


async def active():
    pass


def response(status=200, body=b"", media="text/html", **headers):
    return httpx.Response(status, headers={"content-type": media, **headers}, stream=httpx.ByteStream(body))


def github_candidate():
    platform = REGISTRY["github"]
    return Candidate(platform, "example", platform.profile_url("example"), "submitted", .9)


def test_candidates_are_bounded_deduplicated_and_gravatar_explicit():
    initial = candidates_for("André Contoh", "@andrecord", None)
    repeated = candidates_for("André Contoh", "@andrecord", None)
    assert initial == repeated
    assert len(initial) == 25
    assert all(1 <= len(group) <= 3 and len({candidate.url for candidate in group}) == len(group) for group in initial)
    github = next(group for group in initial if group[0].platform.key == "github")
    assert [(item.identifier, item.source) for item in github] == [("andrecord", "submitted"), ("andrecontoh", "name_joined")]
    assert github[1].similarity == 1
    assert github[0].cache_key(False) != github[0].cache_key(True)
    assert candidates_for("名", "/bad", None) == []
    gravatar = candidates_for("André Contoh", None, " TEST@EXAMPLE.INVALID ")[-1][0]
    assert gravatar.identifier == hashlib.sha256(b"test@example.invalid").hexdigest()
    assert gravatar.url == GRAVATAR.profile_url(gravatar.identifier)
    assert gravatar.similarity is None


def test_robots_wildcard_and_crawl_delay_are_applied():
    seen = []

    async def run():
        def handler(request):
            seen.append(str(request.url))
            if request.url.path == "/robots.txt":
                return response(body=b"User-agent: *\nDisallow: /exam*\nAllow: /example/$\nCrawl-delay: 2\n", media="text/plain")
            return response(404)

        gate = Gate()
        client = ProbeClient(gate, httpx.MockTransport(handler))
        try:
            candidate = github_candidate()
            assert (await client.probe(candidate, active)).match.reason == "robots_disallowed"
            allowed = Candidate(candidate.platform, candidate.identifier, candidate.url + "/", "submitted", .9)
            assert (await client.probe(allowed, active)).match.outcome == "NOT_FOUND"
            assert len(seen) == 2
            assert gate.grants == [("github.com", 0), ("github.com", 2)]
        finally:
            await client.close()

    asyncio.run(run())


@pytest.mark.parametrize(("location", "reason", "requests"), [
    ("https://example.invalid/example", "redirect_blocked", 2),
    ("https://127.0.0.1/example", "redirect_blocked", 2),
    ("http://github.com/example", "redirect_blocked", 2),
    ("https://github.com:444/example", "redirect_blocked", 2),
    ("/login", "login_required", 2),
    ("/another-profile", "redirect_blocked", 2),
    ("/example/", "profile_metadata", 3),
])
def test_redirect_only_reaches_same_profile(location, reason, requests):
    async def run():
        seen = []

        def handler(request):
            seen.append(str(request.url))
            if request.url.path == "/robots.txt":
                return response(404)
            if request.url.path == "/example":
                return response(302, location=location, **{"set-cookie": "tracking=value; Path=/"})
            assert not request.headers.get("cookie")
            return response(body=b"<meta property='og:type' content='profile'><meta property='og:url' content='https://github.com/example/'>")

        client = ProbeClient(Gate(), httpx.MockTransport(handler))
        try:
            assert (await client.probe(github_candidate(), active)).match.reason == reason
            assert len(seen) == requests
        finally:
            await client.close()
    asyncio.run(run())


@pytest.mark.parametrize(("scenario", "reason"), [
    ("timeout", "timeout"), ("connect", "network_error"), ("rate", "rate_limited"),
    ("robots", "robots_unavailable"), ("compressed", "compressed_response"), ("loop", "redirect_limit"),
])
def test_inconclusive_fetch_never_becomes_profile(scenario, reason):
    async def run():
        def handler(request):
            if request.url.path == "/robots.txt":
                return response(403 if scenario == "robots" else 404)
            if scenario == "timeout":
                raise httpx.ReadTimeout("fixture")
            if scenario == "connect":
                raise httpx.ConnectError("fixture")
            if scenario == "compressed":
                return response(body=b"encoded", **{"content-encoding": "gzip"})
            if scenario == "loop":
                return response(302, location="/example")
            return response(429, **{"retry-after": "120"})

        gate = Gate()
        client = ProbeClient(gate, httpx.MockTransport(handler))
        try:
            now = datetime.now(UTC)
            result = await client.probe(github_candidate(), active)
            assert result.match.outcome == "INDETERMINATE"
            assert result.match.reason == reason
            if scenario == "rate":
                assert gate.deferrals[0][0] == "github.com"
                assert gate.deferrals[0][1] >= now + timedelta(seconds=120)
        finally:
            await client.close()
    asyncio.run(run())


def test_retry_after_accepts_http_date_and_rejects_invalid_value():
    now = datetime(2026, 12, 9, tzinfo=UTC)
    assert retry_time("Wed, 09 Dec 2026 00:00:30 GMT", now) == now + timedelta(seconds=30)
    assert retry_time("invalid", now) is None


@pytest.mark.parametrize("address", ["127.0.0.1", "169.254.1.1", "::1", "::ffff:10.1.2.3", "224.0.0.1", "64:ff9b::a00:1"])
def test_transport_rejects_non_public_resolution(address):
    async def run():
        async def resolve(host):
            assert host == "github.com"
            return ["140.82.112.3", address]
        transport = PublicTransport(resolve, httpx.MockTransport(lambda _: pytest.fail("no request expected")))
        with pytest.raises(ProbeUnavailable, match="non_public_address"):
            await transport.handle_async_request(httpx.Request("GET", "https://github.com/example"))
    asyncio.run(run())


def test_transport_pins_address_preserving_host_and_sni():
    async def run():
        def handle(request):
            assert request.url.host == "140.82.112.3"
            assert request.headers["Host"] == "github.com"
            assert request.extensions["sni_hostname"] == "github.com"
            return response(404)

        async def resolve(host):
            return ["140.82.112.3"]

        async with httpx.AsyncClient(transport=PublicTransport(resolve, httpx.MockTransport(handle))) as client:
            assert (await client.get("https://github.com/example")).status_code == 404
            with pytest.raises(ProbeUnavailable, match="origin_blocked"):
                await client.get("https://example.invalid/example")
    asyncio.run(run())


def test_avatar_needs_matching_media_and_signature():
    url = GRAVATAR.profile_url("f" * 64)
    assert classify("gravatar", url, url, 200, "image/png", b"\x89PNG\r\n\x1a\n") == Match("FOUND", "gravatar_image", 200)
    assert classify("gravatar", url, url, 200, "image/png", b"not an image").outcome == "INDETERMINATE"
