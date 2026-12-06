"""Public profile URL patterns. Rendering a URL only produces a candidate."""

import re
from urllib.parse import quote, urlsplit

from pydantic import BaseModel, ConfigDict, PositiveInt, model_validator


class Platform(BaseModel):
    model_config = ConfigDict(frozen=True)

    key: str
    name: str
    host: str
    url_template: str
    identifier_pattern: str
    requests_per_minute: PositiveInt = 6
    fold_case: bool = True
    strip_at: bool = True

    @model_validator(mode="after")
    def validate_template(self) -> "Platform":
        if self.url_template.count("{identifier}") != 1:
            raise ValueError("Profile URL must have exactly one identifier slot")
        rendered = urlsplit(self.url_template.format(identifier="test"))
        if rendered.scheme != "https" or rendered.netloc != self.host:
            raise ValueError("Profile URL must use the registered HTTPS origin")
        re.compile(self.identifier_pattern, re.ASCII)
        return self

    def profile_url(self, identifier: str) -> str:
        candidate = identifier.strip()
        if self.strip_at:
            candidate = candidate.removeprefix("@")
        if len(candidate) > 255 or not re.fullmatch(self.identifier_pattern, candidate, re.ASCII):
            raise ValueError(f"Invalid identifier for {self.key}")
        if self.fold_case:
            candidate = candidate.lower()
        return self.url_template.format(identifier=quote(candidate, safe=""))


PLATFORMS = (
    Platform(key="instagram", name="Instagram", host="www.instagram.com",
             url_template="https://www.instagram.com/{identifier}/", identifier_pattern=r"(?!.*\.\.)[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,28}[A-Za-z0-9_])?"),
    Platform(key="tiktok", name="TikTok", host="www.tiktok.com",
             url_template="https://www.tiktok.com/@{identifier}", identifier_pattern=r"[A-Za-z0-9_](?:[A-Za-z0-9_.]{0,22}[A-Za-z0-9_])"),
    Platform(key="x", name="X", host="x.com",
             url_template="https://x.com/{identifier}", identifier_pattern=r"[A-Za-z0-9_]{1,15}"),
    Platform(key="facebook", name="Facebook", host="www.facebook.com",
             url_template="https://www.facebook.com/{identifier}", identifier_pattern=r"[A-Za-z0-9](?:[A-Za-z0-9.]{3,48}[A-Za-z0-9])"),
    Platform(key="youtube", name="YouTube", host="www.youtube.com",
             url_template="https://www.youtube.com/@{identifier}", identifier_pattern=r"[A-Za-z0-9][A-Za-z0-9_.-]{1,28}[A-Za-z0-9]"),
    Platform(key="linkedin", name="LinkedIn", host="www.linkedin.com",
             url_template="https://www.linkedin.com/in/{identifier}/", identifier_pattern=r"[A-Za-z0-9][A-Za-z0-9-]{1,98}[A-Za-z0-9]"),
    Platform(key="reddit", name="Reddit", host="www.reddit.com",
             url_template="https://www.reddit.com/user/{identifier}/", identifier_pattern=r"[A-Za-z0-9_-]{3,20}"),
    Platform(key="github", name="GitHub", host="github.com",
             url_template="https://github.com/{identifier}", identifier_pattern=r"(?!.*--)[A-Za-z0-9](?:[A-Za-z0-9-]{0,37}[A-Za-z0-9])?"),
    Platform(key="threads", name="Threads", host="www.threads.com",
             url_template="https://www.threads.com/@{identifier}", identifier_pattern=r"[A-Za-z0-9_][A-Za-z0-9_.]{0,29}"),
    Platform(key="twitch", name="Twitch", host="www.twitch.tv",
             url_template="https://www.twitch.tv/{identifier}", identifier_pattern=r"[A-Za-z0-9_]{4,25}"),
    Platform(key="pinterest", name="Pinterest", host="www.pinterest.com",
             url_template="https://www.pinterest.com/{identifier}/", identifier_pattern=r"[A-Za-z0-9_]{3,30}"),
    Platform(key="medium", name="Medium", host="medium.com",
             url_template="https://medium.com/@{identifier}", identifier_pattern=r"[A-Za-z0-9_]{1,50}"),
    Platform(key="devto", name="DEV Community", host="dev.to",
             url_template="https://dev.to/{identifier}", identifier_pattern=r"[A-Za-z0-9_]{1,30}"),
    Platform(key="gitlab", name="GitLab", host="gitlab.com",
             url_template="https://gitlab.com/{identifier}", identifier_pattern=r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,253}[A-Za-z0-9_]"),
    Platform(key="bitbucket", name="Bitbucket", host="bitbucket.org",
             url_template="https://bitbucket.org/{identifier}/", identifier_pattern=r"[A-Za-z0-9][A-Za-z0-9_-]{1,29}"),
    Platform(key="codepen", name="CodePen", host="codepen.io",
             url_template="https://codepen.io/{identifier}", identifier_pattern=r"[A-Za-z0-9_]{3,30}"),
    Platform(key="behance", name="Behance", host="www.behance.net",
             url_template="https://www.behance.net/{identifier}", identifier_pattern=r"[A-Za-z0-9][A-Za-z0-9_-]{2,39}"),
    Platform(key="dribbble", name="Dribbble", host="dribbble.com",
             url_template="https://dribbble.com/{identifier}", identifier_pattern=r"[A-Za-z0-9_]{2,32}"),
    Platform(key="vimeo", name="Vimeo", host="vimeo.com",
             url_template="https://vimeo.com/{identifier}", identifier_pattern=r"[A-Za-z][A-Za-z0-9_-]{2,49}"),
    Platform(key="soundcloud", name="SoundCloud", host="soundcloud.com",
             url_template="https://soundcloud.com/{identifier}", identifier_pattern=r"[A-Za-z0-9][A-Za-z0-9_-]{1,24}"),
    Platform(key="flickr", name="Flickr", host="www.flickr.com",
             url_template="https://www.flickr.com/people/{identifier}/", identifier_pattern=r"[A-Za-z0-9_][A-Za-z0-9_-]{2,49}"),
    Platform(key="unsplash", name="Unsplash", host="unsplash.com",
             url_template="https://unsplash.com/@{identifier}", identifier_pattern=r"[A-Za-z0-9_]{2,30}"),
    Platform(key="telegram", name="Telegram", host="t.me",
             url_template="https://t.me/{identifier}", identifier_pattern=r"[A-Za-z][A-Za-z0-9_]{3,30}[A-Za-z0-9]"),
    Platform(key="bluesky", name="Bluesky", host="bsky.app",
             url_template="https://bsky.app/profile/{identifier}.bsky.social", identifier_pattern=r"[A-Za-z](?:[A-Za-z0-9-]{1,16}[A-Za-z0-9])"),
    Platform(key="hackernews", name="Hacker News", host="news.ycombinator.com",
             url_template="https://news.ycombinator.com/user?id={identifier}", identifier_pattern=r"[A-Za-z0-9_-]{2,15}", fold_case=False),
)

# Callers provide a SHA-256 digest of the trimmed, lowercase email.
# d=404 asks Gravatar to use HTTP 404 when no avatar exists.
GRAVATAR = Platform(
    key="gravatar",
    name="Gravatar",
    host="gravatar.com",
    url_template="https://gravatar.com/avatar/{identifier}?d=404",
    identifier_pattern=r"[0-9a-f]{64}",
    strip_at=False,
)

REGISTRY = {platform.key: platform for platform in (*PLATFORMS, GRAVATAR)}
