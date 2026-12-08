"""Deterministic evidence rules for bounded public profile responses."""

from dataclasses import dataclass
from html.parser import HTMLParser
import re
from typing import Literal
from urllib.parse import urlsplit


@dataclass(frozen=True)
class Match:
    outcome: Literal["FOUND", "NOT_FOUND", "INDETERMINATE"]
    reason: str
    status: int | None = None


class Metadata(HTMLParser):
    def __init__(self):
        super().__init__()
        self.in_title = False
        self.title = []
        self.profile_type = False
        self.urls = []

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        if tag == "title":
            self.in_title = True
        if tag == "link" and (attributes.get("rel") or "").lower() == "canonical":
            self.urls.append(attributes.get("href"))
        if tag == "meta":
            name = (attributes.get("property") or "").lower()
            content = attributes.get("content")
            if name == "og:type":
                self.profile_type |= (content or "").lower() in {"profile", "object/profile"}
            if name == "og:url":
                self.urls.append(content)

    def handle_endtag(self, tag):
        if tag == "title":
            self.in_title = False

    def handle_data(self, data):
        if self.in_title:
            self.title.append(data)


LOGIN_PATH = re.compile(r"(?:^|/)(?:login|log-in|signin|sign-in|sign_in|session|auth)(?:/|$)", re.I)
LOGIN_TITLE = re.compile(r"^(?:log[ -]?in|sign[ -]?in|masuk)\b")
MISSING_TITLE = re.compile(r"^(?:page not found|profile not found|user not found|account not found|404)(?:\b|$)")

def avatar_image(media: str, body: bytes) -> bool:
    signatures = {"image/jpeg": (b"\xff\xd8\xff",), "image/png": (b"\x89PNG\r\n\x1a\n",), "image/gif": (b"GIF87a", b"GIF89a")}
    if media in signatures:
        return body.startswith(signatures[media])
    if media == "image/webp":
        return body[:4] == b"RIFF" and body[8:12] == b"WEBP"
    if media == "image/avif":
        return body[4:12] in {b"ftypavif", b"ftypavis"}
    return False


def same_profile(actual: str, expected: str) -> bool:
    try:
        a, b = urlsplit(actual), urlsplit(expected)
    except ValueError:
        return False
    return (a.scheme, a.netloc, a.path.rstrip("/"), a.query) == (
        b.scheme, b.netloc, b.path.rstrip("/"), b.query
    )


def classify(platform: str, candidate_url: str, response_url: str, status: int, content_type: str, body: bytes) -> Match:
    if status == 429:
        return Match("INDETERMINATE", "rate_limited", status)
    if status in {401, 403}:
        return Match("INDETERMINATE", "access_restricted", status)
    if LOGIN_PATH.search(urlsplit(response_url).path):
        return Match("INDETERMINATE", "login_required", status)
    # A redirected 404 might belong to a shared error endpoint.
    if status in {404, 410} and same_profile(response_url, candidate_url):
        return Match("NOT_FOUND", "http_not_found", status)
    if status != 200:
        return Match("INDETERMINATE", "unexpected_status", status)
    media = content_type.split(";", 1)[0].strip().lower()
    if platform == "gravatar" and avatar_image(media, body) and same_profile(response_url, candidate_url):
        return Match("FOUND", "gravatar_image", status)
    if media not in {"text/html", "application/xhtml+xml"}:
        return Match("INDETERMINATE", "unexpected_media", status)
    metadata = Metadata()
    metadata.feed(body.decode("utf-8", errors="replace"))
    title = " ".join("".join(metadata.title).lower().split())
    if LOGIN_TITLE.search(title):
        return Match("INDETERMINATE", "login_required", status)
    if MISSING_TITLE.search(title) and same_profile(response_url, candidate_url):
        return Match("NOT_FOUND", "soft_404", status)
    if metadata.profile_type and same_profile(response_url, candidate_url) and any(
        url and same_profile(url, candidate_url) for url in metadata.urls
    ):
        return Match("FOUND", "profile_metadata", status)
    return Match("INDETERMINATE", "ambiguous", status)
