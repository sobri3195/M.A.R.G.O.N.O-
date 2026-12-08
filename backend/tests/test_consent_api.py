import asyncio
import os
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine

from margono.api import COOKIE, create_app, digest
from margono.contracts import NOTICE_VERSION, SCOPE
from margono.mail import Settings


pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="Requires migrated disposable PostgreSQL")
PROD = "https://margono.example.com"
DEMO = "http://127.0.0.1:4173"


@dataclass
class Mailbox:
    messages: list[tuple[str, str, str]] = field(default_factory=list)
    unavailable: bool = False

    async def send_link(self, recipient, purpose, url):
        if self.unavailable:
            raise OSError("SMTP unavailable")
        self.messages.append((recipient, purpose, url))

    def proof(self, recipient, purpose):
        url = next(url for address, kind, url in reversed(self.messages) if (address, kind) == (recipient, purpose))
        return {"purpose": purpose, "token": url.rsplit("/", 1)[-1]}


@pytest.fixture
def production():
    mailbox = Mailbox()
    settings = Settings(os.environ["DATABASE_URL"], PROD, False)
    with (
        TestClient(create_app(settings, mailbox), base_url=PROD) as client,
        TestClient(create_app(settings, mailbox), base_url=PROD) as guest,
    ):
        yield client, guest, mailbox


def address():
    return f"{uuid4().hex[:12]}@example.com"


def login(client, mailbox, email=None):
    email = email or address()
    response = client.post("/api/auth/login", json={"email": email})
    assert response.status_code == 202
    assert response.json() == {"demo_link": None}
    proof = mailbox.proof(email, "login")
    signed_in = client.post("/api/proofs/confirm", json=proof)
    assert signed_in.json()["status"] == "SIGNED_IN"
    cookie = signed_in.headers["set-cookie"].lower()
    assert cookie.startswith(f"{COOKIE}=")
    assert all(flag in cookie for flag in ("httponly", "secure", "samesite=strict", "path=/api"))
    return proof


def new_subject(client, email=None):
    response = client.post("/api/subjects", json={"full_name": "Nama Rekaan", "email": email or address(), "handle": "@rekaan"})
    assert response.status_code == 201, response.json()
    assert response.json()["consent"]["status"] == "PENDING"
    return response.json()


def update_database(sql, **values):
    async def run():
        engine = create_async_engine(os.environ["DATABASE_URL"])
        try:
            async with engine.begin() as connection:
                await connection.execute(text(sql), values)
        finally:
            await engine.dispose()

    asyncio.run(run())


def test_passwordless_confirm_logout_and_replay(production):
    client, guest, mailbox = production
    assert client.get("/api/subjects").status_code == 401
    proof = login(client, mailbox)
    assert client.get("/api/session").json()["user"]["role"] == "USER"
    assert guest.post("/api/proofs/confirm", json=proof).status_code == 410
    assert client.post("/api/auth/logout", json={}).status_code == 204
    assert client.get("/api/session").json()["user"] is None


def test_subject_grants_and_withdraws_without_operator_session(production):
    client, guest, mailbox = production
    operator_email = address()
    login(client, mailbox, operator_email)
    subject = new_subject(client)
    url = f"/api/subjects/{subject['id']}"
    assert client.post(url + "/scans", json={}).status_code == 409
    sent = client.post(url + "/invite", json={})
    assert sent.status_code == 202
    assert sent.json()["demo_link"] is None
    resent = client.post(url + "/invite", json={})
    assert resent.status_code == 202
    assert sum(purpose == "grant" for _, purpose, _ in mailbox.messages) == 1
    proof = mailbox.proof(subject["email"], "grant")
    # Allow issuance of a second still-valid token for the same ungranted state.
    update_database(
        "UPDATE email_challenges SET issued_at=now() - interval '2 minutes' WHERE token_digest=:digest",
        digest=digest(proof["token"]),
    )
    assert client.post(url + "/invite", json={}).status_code == 202
    stale_grant = mailbox.proof(subject["email"], "grant")
    assert stale_grant != proof
    notice = guest.post("/api/proofs/inspect", json=proof).json()
    assert notice["notice_version"] == NOTICE_VERSION
    assert notice["scope"] == SCOPE
    assert notice["operator_email"] == operator_email
    assert guest.get("/api/session").json()["user"] is None
    assert guest.post("/api/proofs/confirm", json=proof).status_code == 422
    assert guest.post("/api/proofs/confirm", json={**proof, "accepted": "yes", "notice_version": NOTICE_VERSION}).status_code == 422
    assert guest.post("/api/proofs/confirm", json={**proof, "accepted": True, "notice_version": "obsolete"}).status_code == 409
    assert client.get(url).json()["consent"]["status"] == "PENDING"
    confirmation = {**proof, "accepted": True, "notice_version": NOTICE_VERSION}
    with ThreadPoolExecutor(2) as pool:
        responses = list(pool.map(lambda _: guest.post("/api/proofs/confirm", json=confirmation), range(2)))
    assert sorted(response.status_code for response in responses) == [200, 410]
    granted = next(response for response in responses if response.status_code == 200)
    assert granted.json()["withdrawal_link"].endswith(f"#tarik/{subject['id']}")
    assert client.get(url).json()["consent"]["granted_at"]
    assert client.get("/api/subjects").json()[0]["consent"]["status"] == "GRANTED"
    assert guest.post(url + "/withdraw", json={}).status_code == 202
    assert client.get(url).json()["consent"]["status"] == "GRANTED"
    withdraw = mailbox.proof(subject["email"], "withdraw")
    assert guest.post("/api/proofs/confirm", json=withdraw).json()["status"] == "REVOKED"
    assert guest.post("/api/proofs/confirm", json=withdraw).status_code == 410
    assert client.get(url).json()["consent"]["revoked_at"]
    assert client.get("/api/subjects").json()[0]["consent"]["status"] == "REVOKED"
    assert client.post(url + "/scans", json={}).status_code == 409
    assert guest.post("/api/proofs/confirm", json={**confirmation, **stale_grant}).status_code == 410


def test_expired_proof_is_rejected(production):
    client, guest, mailbox = production
    login(client, mailbox)
    subject = new_subject(client)
    url = f"/api/subjects/{subject['id']}"
    client.post(url + "/invite", json={})
    proof = mailbox.proof(subject["email"], "grant")
    update_database(
        "UPDATE email_challenges SET issued_at=now() - interval '30 minutes', expires_at=now() - interval '15 minutes' WHERE token_digest=:digest",
        digest=digest(proof["token"]),
    )
    assert guest.post("/api/proofs/inspect", json=proof).status_code == 410
    assert guest.post("/api/proofs/confirm", json={**proof, "accepted": True, "notice_version": NOTICE_VERSION}).status_code == 410
    assert client.get(url).json()["consent"]["status"] == "PENDING"


def test_user_boundary_and_admin_visibility(production):
    client, other, mailbox = production
    login(client, mailbox)
    subject = new_subject(client)
    other_email = address()
    login(other, mailbox, other_email)
    url = f"/api/subjects/{subject['id']}"
    assert other.get("/api/subjects").json() == []
    assert other.get(url).status_code == 404
    assert other.post(url + "/invite", json={}).status_code == 404
    assert other.post(url + "/scans", json={}).status_code == 404
    assert other.get(url + "/radar").status_code == 404
    assert other.post(url + "/withdraw", json={}).json() == {"demo_link": None}
    assert all(recipient != subject["email"] for recipient, _, _ in mailbox.messages)
    update_database("UPDATE users SET role='ADMIN' WHERE email_normalized=:email", email=other_email)
    assert other.get("/api/session").json()["user"]["role"] == "ADMIN"
    assert other.get(url).json()["id"] == subject["id"]


def test_field_validation_and_browser_request_policy(production):
    client, _, mailbox = production
    login(client, mailbox)
    invalid = client.post("/api/subjects", json={"full_name": "", "email": "", "handle": "bad/handle"})
    assert invalid.status_code == 422
    assert invalid.headers["content-type"] == "application/problem+json"
    assert set(invalid.json()["errors"]) == {"full_name", "email", "handle"}
    assert invalid.json()["status"] == 422
    email = client.post("/api/subjects", json={"full_name": "Nama Contoh", "email": "invalid"})
    assert list(email.json()["errors"]) == ["email"]
    assert client.post("/api/auth/logout", json={}, headers={"Origin": "https://foreign.example.com"}).status_code == 403
    assert client.post("/api/auth/logout", data={"logout": "1"}).status_code == 415
    assert client.get("/api/session").json()["user"]
    assert client.post("/api/auth/demo", json={}).status_code == 404


def test_email_failure_allows_retry(production):
    client, _, mailbox = production
    email = address()
    mailbox.unavailable = True
    assert client.post("/api/auth/login", json={"email": email}).status_code == 503
    mailbox.unavailable = False
    login(client, mailbox, email)


def test_demo_is_isolated_and_skips_email():
    mailbox = Mailbox()
    settings = Settings(os.environ["DATABASE_URL"], DEMO, True)
    with (
        TestClient(create_app(settings, mailbox), base_url=DEMO) as client,
        TestClient(create_app(settings, mailbox), base_url=DEMO) as other,
    ):
        assert client.post("/api/auth/login", json={"email": address()}).status_code == 404
        assert client.post("/api/auth/demo", json={}).json()["is_demo"] is True
        assert other.post("/api/auth/demo", json={}).json()["is_demo"] is True
        assert client.post("/api/subjects", json={"full_name": "Nama Rekaan", "email": address()}).status_code == 422
        subject = new_subject(client, "synthetic@example.invalid")
        assert subject["is_demo"] is True
        url = f"/api/subjects/{subject['id']}"
        issued = client.post(url + "/invite", json={}).json()
        proof = {"purpose": "grant", "token": issued["demo_link"].rsplit("/", 1)[-1]}
        assert other.post("/api/proofs/inspect", json=proof).status_code == 410
        assert client.post("/api/proofs/confirm", json={**proof, "accepted": True, "notice_version": NOTICE_VERSION}).status_code == 200
        assert other.post(url + "/withdraw", json={}).json() == {"demo_link": None}
        assert client.get(url).json()["consent"]["status"] == "GRANTED"
        launch = client.post(url + "/scans", json={})
        assert launch.status_code == 202, launch.json()
        result = client.get(url + "/radar").json()
        assert result["scan"]["status"] == "COMPLETED"
        assert result["findings"]
        assert {item["status"] for item in result["findings"]} == {"PENDING"}
        assert {item["platform_key"] for item in result["findings"]} == {"github", "reddit"}
        assert not mailbox.messages
