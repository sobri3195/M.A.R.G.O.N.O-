"""Build and probe only the public profile URLs allowed by the registry."""

import asyncio
import hashlib
import ipaddress
import re
import socket
import unicodedata
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from difflib import SequenceMatcher
from email.utils import parsedate_to_datetime
from html import escape
from http.cookiejar import CookieJar, DefaultCookiePolicy
import math
from typing import Protocol
from urllib.parse import unquote

import httpx
from protego import Protego

from .matcher import LOGIN_PATH, Match, classify, same_profile
from .platforms import GRAVATAR, PLATFORMS, Platform


AGENT = "MARGONO"
MAX_BODY = 256 * 1024
MAX_ROBOTS = 512 * 1024
NETWORK_LIMIT = 6
REDIRECT_CODES = {301, 302, 303, 307, 308}
PUBLIC_HOSTS = {platform.host for platform in (*PLATFORMS, GRAVATAR)}
NAT64 = ipaddress.ip_network("64:ff9b::/96")
Guard = Callable[[], Awaitable[None]]


class ProbeUnavailable(Exception):
    """A condition that prevents a reliable classification."""


class RateGate(Protocol):
    async def acquire(self, platform: Platform, guard: Guard, crawl_delay: float = 0) -> None: ...
    async def defer(self, host: str, until: datetime) -> None: ...


@dataclass(frozen=True)
class Candidate:
    platform: Platform
    identifier: str
    url: str
    source: str
    similarity: float | None

    def cache_key(self, demo: bool) -> str:
        context = "demo" if demo else "public"
        return hashlib.sha256(f"matcher-v1:{context}:{self.url}".encode()).hexdigest()


def candidates_for(name: str, handle: str | None, avatar_email: str | None) -> list[list[Candidate]]:
    words = re.findall(r"[a-z0-9]+", unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower())
    joined = "".join(words)
    options = [(handle, "submitted"), (joined, "name_joined"), (".".join(words), "name_dotted")]
    groups = []
    for platform in PLATFORMS:
        distinct: dict[str, Candidate] = {}
        for option, source in options:
            if not option:
                continue
            try:
                url = platform.profile_url(option)
            except ValueError:
                continue
            identifier = option.strip().removeprefix("@")
            if platform.fold_case:
                identifier = identifier.lower()
            comparable = re.sub(r"[^a-z0-9]", "", identifier.lower())
            score = round(SequenceMatcher(None, joined, comparable, autojunk=False).ratio(), 4) if joined else None
            distinct.setdefault(url, Candidate(platform, identifier, url, source, score))
        if distinct:
            groups.append(list(distinct.values()))
    if avatar_email:
        email_hash = hashlib.sha256(avatar_email.strip().lower().encode()).hexdigest()
        groups.append([Candidate(GRAVATAR, email_hash, GRAVATAR.profile_url(email_hash), "gravatar_opt_in", None)])
    return groups


def allowed_origin(url: httpx.URL, host: str) -> bool:
    return url.scheme == "https" and url.host == host and url.port is None and not url.userinfo and not url.fragment


async def resolve_public(host: str) -> list[str]:
    records = await asyncio.get_running_loop().getaddrinfo(host, 443, type=socket.SOCK_STREAM)
    return [record[4][0] for record in records]


def public_address(value: str) -> bool:
    address = ipaddress.ip_address(value)
    if isinstance(address, ipaddress.IPv6Address):
        if address.sixtofour or address.teredo or address in NAT64:
            return False
        address = address.ipv4_mapped or address
    return address.is_global and not (address.is_multicast or address.is_reserved or address.is_link_local)


class PublicTransport(httpx.AsyncBaseTransport):
    """Connect to the vetted address while verifying TLS against the registry hostname."""

    def __init__(self, resolver=resolve_public, transport=None):
        self.resolver = resolver
        self.transport = transport or httpx.AsyncHTTPTransport(
            trust_env=False, limits=httpx.Limits(max_keepalive_connections=0), retries=0,
        )

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        host = request.url.host
        if host not in PUBLIC_HOSTS or not allowed_origin(request.url, host):
            raise ProbeUnavailable("origin_blocked")
        addresses = await self.resolver(host)
        if not addresses or not all(public_address(value) for value in addresses):
            raise ProbeUnavailable("non_public_address")
        guard = request.extensions.get("margono_guard")
        if guard:
            await guard()
        pinned = httpx.Request(
            request.method, request.url.copy_with(host=addresses[0]), headers=request.headers,
            extensions={**request.extensions, "sni_hostname": host},
        )
        return await self.transport.handle_async_request(pinned)

    async def aclose(self):
        await self.transport.aclose()


def retry_time(value: str | None, now: datetime) -> datetime | None:
    if not value:
        return None
    try:
        if value.isascii() and value.isdecimal():
            return now + timedelta(seconds=int(value))
        date = parsedate_to_datetime(value)
        return max(now, date.replace(tzinfo=UTC) if date.tzinfo is None else date.astimezone(UTC))
    except (OverflowError, ValueError, TypeError):
        return None


@dataclass(frozen=True)
class Fetch:
    status: int
    media: str
    body: bytes
    location: str | None = None


@dataclass(frozen=True)
class Observation:
    match: Match
    observed_at: datetime


class RejectCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False


class ProbeClient:
    def __init__(self, gate: RateGate, transport: httpx.AsyncBaseTransport):
        self.gate = gate
        self.client = httpx.AsyncClient(
            transport=transport, trust_env=False, timeout=6, cookies=CookieJar(policy=RejectCookies()),
        )
        self.slots = asyncio.Semaphore(NETWORK_LIMIT)
        self.robots: dict[str, tuple[datetime, Protego]] = {}
        self.robots_locks: dict[str, asyncio.Lock] = {}

    async def close(self):
        await self.client.aclose()

    async def fetch(
        self, platform: Platform, url: httpx.URL, guard: Guard, crawl_delay: float = 0, *, limit=MAX_BODY
    ) -> Fetch:
        if not allowed_origin(url, platform.host):
            raise ProbeUnavailable("origin_blocked")
        # Hold a slot across reservation and request so a delayed request cannot
        # bunch together with later reservations at the same origin.
        async with self.slots:
            await self.gate.acquire(platform, guard, crawl_delay)
            await guard()
            async with asyncio.timeout(8), self.client.stream(
                "GET", url, follow_redirects=False, extensions={"margono_guard": guard},
                headers={"User-Agent": AGENT, "Accept-Encoding": "identity"},
            ) as response:
                until = retry_time(response.headers.get("retry-after"), datetime.now(UTC))
                if response.status_code == 429 and until is None:
                    until = datetime.now(UTC) + timedelta(seconds=60)
                if until:
                    await self.gate.defer(platform.host, until)
                content = bytearray()
                media = response.headers.get("content-type", "")
                if response.status_code == 200:
                    if response.headers.get("content-encoding", "identity").lower() != "identity":
                        raise ProbeUnavailable("compressed_response")
                    async for chunk in response.aiter_raw():
                        content.extend(chunk[:limit - len(content)])
                        if len(content) >= limit:
                            break
                return Fetch(response.status_code, media, bytes(content), response.headers.get("location"))

    def redirect(self, url: httpx.URL, location: str | None, platform: Platform) -> httpx.URL:
        try:
            destination = url.join(location) if location else None
        except (httpx.InvalidURL, ValueError) as exc:
            raise ProbeUnavailable("redirect_blocked") from exc
        if destination is None or not allowed_origin(destination, platform.host):
            raise ProbeUnavailable("redirect_blocked")
        if LOGIN_PATH.search(unquote(destination.path)):
            raise ProbeUnavailable("login_required")
        if not same_profile(str(destination), str(url)):
            raise ProbeUnavailable("redirect_blocked")
        return destination

    async def robots_for(self, platform: Platform, guard: Guard) -> Protego:
        lock = self.robots_locks.setdefault(platform.host, asyncio.Lock())
        async with lock:
            await guard()
            cached = self.robots.get(platform.host)
            if cached and cached[0] > datetime.now(UTC):
                return cached[1]
            url = httpx.URL(f"https://{platform.host}/robots.txt")
            result = await self.fetch(platform, url, guard, limit=MAX_ROBOTS)
            if result.status in REDIRECT_CODES:
                result = await self.fetch(platform, self.redirect(url, result.location, platform), guard, limit=MAX_ROBOTS)
            if result.status not in {200, 404, 410}:
                raise ProbeUnavailable("robots_unavailable")
            if result.status == 200 and result.media.split(";", 1)[0].strip().lower() != "text/plain":
                raise ProbeUnavailable("robots_unavailable")
            if len(result.body) >= MAX_ROBOTS:
                raise ProbeUnavailable("robots_too_large")
            rules = Protego.parse(result.body.decode("utf-8-sig", errors="replace") if result.status == 200 else "")
            delay = rules.crawl_delay(AGENT) or 0
            if 0 < delay <= 86_400:
                await self.gate.defer(platform.host, datetime.now(UTC) + timedelta(seconds=delay))
            self.robots[platform.host] = datetime.now(UTC) + timedelta(hours=1), rules
            return rules

    async def probe(self, candidate: Candidate, guard: Guard) -> Observation:
        try:
            rules = await self.robots_for(candidate.platform, guard)
            url = httpx.URL(candidate.url)
            delay = rules.crawl_delay(AGENT) or 0
            if not math.isfinite(delay) or delay > 86_400:
                raise ProbeUnavailable("domain_cooldown")
            for _ in range(3):
                if not rules.can_fetch(str(url), AGENT):
                    raise ProbeUnavailable("robots_disallowed")
                result = await self.fetch(candidate.platform, url, guard, delay)
                if result.status not in REDIRECT_CODES:
                    match = classify(candidate.platform.key, candidate.url, str(url), result.status, result.media, result.body)
                    return Observation(match, datetime.now(UTC))
                url = self.redirect(url, result.location, candidate.platform)
            raise ProbeUnavailable("redirect_limit")
        except ProbeUnavailable as exc:
            return Observation(Match("INDETERMINATE", str(exc)), datetime.now(UTC))
        except (TimeoutError, httpx.TimeoutException):
            return Observation(Match("INDETERMINATE", "timeout"), datetime.now(UTC))
        except (httpx.TransportError, OSError):
            return Observation(Match("INDETERMINATE", "network_error"), datetime.now(UTC))


class DemoGate:
    async def acquire(self, platform: Platform, guard: Guard, crawl_delay: float = 0):
        await guard()

    async def defer(self, host: str, until: datetime):
        pass


def demo_response(request: httpx.Request) -> httpx.Response:
    if request.url.path == "/robots.txt":
        return httpx.Response(200, headers={"Content-Type": "text/plain"}, stream=httpx.ByteStream(b"User-agent: *\nAllow: /"))
    if request.url.host == "gravatar.com":
        return httpx.Response(200, headers={"Content-Type": "image/png"}, stream=httpx.ByteStream(b"\x89PNG\r\n\x1a\n"))
    if request.url.host in {"github.com", "www.reddit.com"}:
        url = escape(str(request.url), quote=True)
        body = f'<meta property="og:type" content="profile"><link rel="canonical" href="{url}">'
        return httpx.Response(200, headers={"Content-Type": "text/html"}, stream=httpx.ByteStream(body.encode()))
    return httpx.Response(404)
