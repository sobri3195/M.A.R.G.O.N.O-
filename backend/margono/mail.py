"""Delivery through authenticated SMTP over TLS."""

import asyncio
import os
import smtplib
import ssl
from dataclasses import dataclass
from email.message import EmailMessage
from typing import Protocol
from urllib.parse import urlsplit

from .contracts import Purpose

LABELS = {"login": "Masuk ke MARGONO", "grant": "Tinjau persetujuan MARGONO", "withdraw": "Tarik persetujuan MARGONO"}


class Mailer(Protocol):
    async def send_link(self, recipient: str, purpose: Purpose, url: str) -> None: ...


@dataclass(frozen=True)
class Settings:
    database_url: str
    public_url: str
    is_demo: bool

    def __post_init__(self):
        url = urlsplit(self.public_url)
        local_demo = self.is_demo and url.scheme == "http" and url.hostname in {"localhost", "127.0.0.1"}
        if (url.scheme != "https" and not local_demo) or not url.hostname or url.username or url.password:
            raise ValueError("Configure a trusted HTTPS origin for MARGONO_PUBLIC_URL")
        if url.path or url.query or url.fragment:
            raise ValueError("MARGONO_PUBLIC_URL must be an origin without a path, query, or fragment")

    @classmethod
    def from_env(cls):
        mode = os.getenv("MARGONO_MODE", "production")
        if mode not in {"demo", "production"}:
            raise ValueError("MARGONO_MODE must be demo or production")
        return cls(os.environ["DATABASE_URL"], os.environ["MARGONO_PUBLIC_URL"].rstrip("/"), mode == "demo")


@dataclass(frozen=True)
class SmtpMailer:
    host: str
    port: int
    sender: str
    username: str
    password: str

    @classmethod
    def from_env(cls):
        return cls(
            os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "465")), os.environ["SMTP_FROM"],
            os.environ["SMTP_USERNAME"], os.environ["SMTP_PASSWORD"],
        )

    async def send_link(self, recipient: str, purpose: Purpose, url: str) -> None:
        await asyncio.to_thread(self.deliver, recipient, purpose, url)

    def deliver(self, recipient: str, purpose: Purpose, url: str) -> None:
        message = EmailMessage()
        message["From"] = self.sender
        message["To"] = recipient
        message["Subject"] = LABELS[purpose]
        message.set_content(
            f"{LABELS[purpose]} menggunakan tautan berikut. Tautan berlaku 15 menit dan dapat digunakan sekali.\n\n"
            f"{url}\n\nAbaikan email ini jika Anda tidak mengenali permintaan tersebut."
        )
        with smtplib.SMTP_SSL(self.host, self.port, timeout=10, context=ssl.create_default_context()) as client:
            client.login(self.username, self.password)
            client.send_message(message)
