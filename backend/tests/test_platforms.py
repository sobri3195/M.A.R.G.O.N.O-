import hashlib
from urllib.parse import urlsplit

import pytest
from pydantic import ValidationError

from margono.platforms import GRAVATAR, PLATFORMS, REGISTRY, Platform


CANDIDATE_URLS = {
    "instagram": "https://www.instagram.com/example/",
    "tiktok": "https://www.tiktok.com/@example",
    "x": "https://x.com/example",
    "facebook": "https://www.facebook.com/example",
    "youtube": "https://www.youtube.com/@example",
    "linkedin": "https://www.linkedin.com/in/example/",
    "reddit": "https://www.reddit.com/user/example/",
    "github": "https://github.com/example",
    "threads": "https://www.threads.com/@example",
    "twitch": "https://www.twitch.tv/example",
    "pinterest": "https://www.pinterest.com/example/",
    "medium": "https://medium.com/@example",
    "devto": "https://dev.to/example",
    "gitlab": "https://gitlab.com/example",
    "bitbucket": "https://bitbucket.org/example/",
    "codepen": "https://codepen.io/example",
    "behance": "https://www.behance.net/example",
    "dribbble": "https://dribbble.com/example",
    "vimeo": "https://vimeo.com/example",
    "soundcloud": "https://soundcloud.com/example",
    "flickr": "https://www.flickr.com/people/example/",
    "unsplash": "https://unsplash.com/@example",
    "telegram": "https://t.me/example",
    "bluesky": "https://bsky.app/profile/example.bsky.social",
    "hackernews": "https://news.ycombinator.com/user?id=Example",
}


def test_registry_covers_25_distinct_platforms_and_gravatar():
    assert len(PLATFORMS) == 25
    assert {entry.key for entry in PLATFORMS} == set(CANDIDATE_URLS)
    assert set(REGISTRY) == set(CANDIDATE_URLS) | {"gravatar"}
    assert len({entry.host for entry in REGISTRY.values()}) == len(REGISTRY)


@pytest.mark.parametrize(("key", "expected"), CANDIDATE_URLS.items())
def test_public_url_templates(key, expected):
    platform = REGISTRY[key]
    assert platform.profile_url(" @Example ") == expected
    assert urlsplit(expected).netloc == platform.host


def test_gravatar_renders_sha256_only():
    address = "subject@example.invalid"
    digest = hashlib.sha256(address.encode()).hexdigest()
    assert GRAVATAR.profile_url(digest) == f"https://gravatar.com/avatar/{digest}?d=404"
    for value in (address, "@" + digest, "0" * 32):
        with pytest.raises(ValueError):
            GRAVATAR.profile_url(value)


@pytest.mark.parametrize("value", ["", ".", "//evil.example", "a/b", "a?b=c", "www.example:80", "%2f", "a\nb", "ééé", "a" * 256])
def test_profile_url_rejects_unsafe_or_out_of_scope_input(value):
    for platform in REGISTRY.values():
        with pytest.raises(ValueError):
            platform.profile_url(value)


@pytest.mark.parametrize(("key", "value"), [("github", "ab--cd"), ("tiktok", "user."), ("facebook", "abc"), ("bluesky", "me.other.social")])
def test_platform_specific_handle_bounds(key, value):
    with pytest.raises(ValueError):
        REGISTRY[key].profile_url(value)


@pytest.mark.parametrize("template", ["http://example.com/{identifier}", "https://evil.example/{identifier}", "https://example.com/@fixed"])
def test_registry_rejects_invalid_templates(template):
    with pytest.raises(ValidationError):
        Platform(key="test", name="Test", host="example.com", url_template=template, identifier_pattern=r"[a-z]+")
