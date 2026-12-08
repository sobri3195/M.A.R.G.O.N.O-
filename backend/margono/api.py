"""The subject intake, email authentication, and consent API."""

import hashlib
import re
import secrets
from contextlib import asynccontextmanager
from datetime import UTC, datetime, timedelta
from typing import Annotated
from uuid import UUID, uuid4

import httpx
from fastapi import BackgroundTasks, Depends, FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from .contracts import (
    GRAVATAR_NOTICE_VERSION, NOTICE_VERSION, PREVIOUS_NOTICE_VERSION, SCOPE, Confirmation, ConfirmInput, ConsentStatus, Delivery, LoginInput, Operator,
    ProofInput, ProofView, Purpose, SessionState, SubjectInput, SubjectView, normalize_email,
)
from .mail import Mailer, Settings, SmtpMailer
from .probe_budget import DomainBudget
from .probes import DemoGate, ProbeClient, PublicTransport, demo_response
from .radar import ConsentStopped, Radar, RadarState, ScanState
from .storage import challenges, consents, latest_consent, sessions, subjects, users

COOKIE = "margono_session"
PROOF_TTL = timedelta(minutes=15)
SESSION_TTL = timedelta(hours=8)
DELIVERY_COOLDOWN = timedelta(minutes=1)
DEMO_EMAIL = re.compile(r"[a-z0-9][a-z0-9._+-]{0,63}@example\.invalid")
EMAIL = TypeAdapter(EmailStr)


def digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def problem(status: int, title: str, detail: str, **extensions) -> JSONResponse:
    return JSONResponse(
        {"type": "about:blank", "title": title, "status": status, "detail": detail, **extensions},
        status_code=status,
        media_type="application/problem+json",
    )


def expired() -> HTTPException:
    return HTTPException(410, "Tautan tidak berlaku, sudah digunakan, atau kedaluwarsa. Minta tautan baru.")


def consent_status(event) -> ConsentStatus:
    if not event:
        return ConsentStatus(status="PENDING")
    return ConsentStatus(
        status="REVOKED" if event.revoked_at else "GRANTED", notice_version=event.notice_version,
        scope=event.scope, granted_at=event.granted_at, revoked_at=event.revoked_at,
    )


def subject_view(subject, event) -> SubjectView:
    return SubjectView(
        id=subject.id, full_name=subject.full_name, email=subject.email_normalized,
        handle=subject.handle, is_demo=subject.is_demo, consent=consent_status(event),
    )


def create_app(settings: Settings, mailer: Mailer | None = None, *, probe_transport=None) -> FastAPI:
    if not settings.is_demo and mailer is None:
        raise ValueError("Production requires an email adapter")
    engine = create_async_engine(settings.database_url, hide_parameters=True)
    session_factory = async_sessionmaker(engine)
    transport = probe_transport or (httpx.MockTransport(demo_response) if settings.is_demo else PublicTransport())
    gate = DemoGate() if settings.is_demo else DomainBudget(session_factory)
    radar = Radar(session_factory, ProbeClient(gate, transport), demo=settings.is_demo)
    secure_cookie = settings.public_url.startswith("https://")

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        try:
            yield
        finally:
            await radar.client.close()
            await engine.dispose()

    app = FastAPI(title="MARGONO", lifespan=lifespan)

    async def database():
        async with session_factory() as db:
            yield db

    Db = Annotated[AsyncSession, Depends(database)]

    @app.middleware("http")
    async def api_headers(request: Request, call_next):
        if request.url.path.startswith("/api/"):
            if request.method == "POST":
                origin = request.headers.get("origin")
                if origin and origin != settings.public_url:
                    return problem(403, "Forbidden", "Origin tidak diizinkan.")
                media_type = request.headers.get("content-type", "").split(";", 1)[0].strip().lower()
                if media_type != "application/json":
                    return problem(415, "Unsupported Media Type", "Gunakan application/json.")
            response = await call_next(request)
            response.headers["Cache-Control"] = "no-store"
            response.headers["Referrer-Policy"] = "no-referrer"
            return response
        return await call_next(request)

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errors = {}
        for item in exc.errors():
            field = ".".join(str(part) for part in item["loc"][1:]) or "_form"
            errors.setdefault(field, []).append(item["msg"])
        return problem(422, "Unprocessable Entity", "Periksa kembali isian.", errors=errors)

    async def authenticated(request: Request, db: Db) -> Operator | None:
        token = request.cookies.get(COOKIE)
        if not token:
            return None
        row = (await db.execute(
            select(users).join(sessions, users.c.id == sessions.c.user_id).where(
                sessions.c.token_digest == digest(token), sessions.c.expires_at > datetime.now(UTC),
                sessions.c.is_demo == settings.is_demo,
            )
        )).one_or_none()
        return Operator(id=row.id, email=row.email_normalized, role=row.role) if row else None

    async def require_operator(user: Annotated[Operator | None, Depends(authenticated)]) -> Operator:
        if user is None:
            raise HTTPException(401, "Masuk untuk melanjutkan.")
        return user

    Current = Annotated[Operator, Depends(require_operator)]
    OptionalOperator = Annotated[Operator | None, Depends(authenticated)]

    async def start_session(db: AsyncSession, request: Request, response: Response, user_id: UUID):
        old_token = request.cookies.get(COOKIE)
        if old_token:
            await db.execute(delete(sessions).where(sessions.c.token_digest == digest(old_token)))
        token = secrets.token_urlsafe(32)
        await db.execute(insert(sessions).values(
            token_digest=digest(token), user_id=user_id, is_demo=settings.is_demo,
            expires_at=datetime.now(UTC) + SESSION_TTL,
        ))
        await db.commit()
        response.set_cookie(
            COOKIE, token, max_age=int(SESSION_TTL.total_seconds()), httponly=True, secure=secure_cookie,
            samesite="strict", path="/api",
        )

    def visible_subjects(operator: Operator):
        statement = select(subjects).where(subjects.c.is_demo == settings.is_demo)
        if operator.role != "ADMIN" or settings.is_demo:
            statement = statement.where(subjects.c.owner_id == operator.id)
        return statement

    async def get_subject(db: AsyncSession, subject_id: UUID, operator: Operator, *, lock=False):
        statement = visible_subjects(operator).where(subjects.c.id == subject_id)
        row = (await db.execute(statement.with_for_update() if lock else statement)).one_or_none()
        if not row:
            raise HTTPException(404, "Subjek tidak ditemukan.")
        return row

    async def send_proof(db: AsyncSession, purpose: Purpose, recipient: str, subject_id=None, consent_id=None):
        # Serialize deliveries to an address across app workers without storing raw tokens.
        await db.execute(select(func.pg_advisory_xact_lock(func.hashtextextended(recipient, 0))))
        now = datetime.now(UTC)
        if not settings.is_demo:
            previous = await db.scalar(
                select(challenges.c.id).where(
                    challenges.c.recipient == recipient, challenges.c.purpose == purpose,
                    challenges.c.issued_at > now - DELIVERY_COOLDOWN,
                ).limit(1)
            )
            if previous:
                return Delivery()
        token = secrets.token_urlsafe(32)
        challenge_id = uuid4()
        await db.execute(insert(challenges).values(
            id=challenge_id, token_digest=digest(token), recipient=recipient, purpose=purpose,
            subject_id=subject_id, expected_consent_id=consent_id, issued_at=now, expires_at=now + PROOF_TTL,
            notice_version=NOTICE_VERSION if purpose == "grant" else None,
            scope=SCOPE if purpose == "grant" else None,
        ))
        await db.commit()
        link = f"{settings.public_url}/#konfirmasi/{purpose}/{token}"
        if settings.is_demo:
            return Delivery(demo_link=link)
        assert mailer is not None
        try:
            await mailer.send_link(recipient, purpose, link)
        except OSError as exc:
            await db.execute(delete(challenges).where(challenges.c.id == challenge_id, challenges.c.consumed_at.is_(None)))
            await db.commit()
            raise HTTPException(503, "Email belum dapat dikirim. Coba lagi nanti.") from exc
        return Delivery()

    async def get_proof(db: AsyncSession, data: ProofInput, operator: Operator | None, *, lock=False):
        statement = select(challenges).where(
            challenges.c.token_digest == digest(data.token), challenges.c.purpose == data.purpose,
        )
        proof = (await db.execute(statement.with_for_update() if lock else statement)).one_or_none()
        if not proof or proof.consumed_at or proof.expires_at <= datetime.now(UTC):
            raise expired()
        if proof.subject_id:
            subject_query = select(subjects).where(
                subjects.c.id == proof.subject_id, subjects.c.is_demo == settings.is_demo,
                subjects.c.email_normalized == proof.recipient,
            )
            subject = (await db.execute(subject_query.with_for_update() if lock else subject_query)).one_or_none()
            if not subject or (settings.is_demo and (not operator or operator.id != subject.owner_id)):
                raise expired()
            return proof, subject
        if settings.is_demo:
            raise expired()
        return proof, None

    def withdrawal_url(subject_id: UUID) -> str:
        return f"{settings.public_url}/#tarik/{subject_id}"

    @app.get("/api/session", response_model=SessionState)
    async def get_session(user: OptionalOperator):
        return SessionState(is_demo=settings.is_demo, user=user)

    @app.post("/api/auth/demo", response_model=SessionState)
    async def demo_login(db: Db, request: Request, response: Response):
        if not settings.is_demo:
            raise HTTPException(404)
        user_id = uuid4()
        user = Operator(id=user_id, email=f"operator-{user_id.hex}@example.invalid", role="USER")
        await db.execute(insert(users).values(id=user.id, email_normalized=user.email, role=user.role))
        await start_session(db, request, response, user.id)
        return SessionState(is_demo=True, user=user)

    @app.post("/api/auth/login", response_model=Delivery, status_code=202)
    async def login(data: LoginInput, db: Db):
        if settings.is_demo:
            raise HTTPException(404)
        return await send_proof(db, "login", data.email)

    @app.post("/api/auth/logout", status_code=204)
    async def logout(request: Request, db: Db):
        token = request.cookies.get(COOKIE)
        if token:
            await db.execute(delete(sessions).where(sessions.c.token_digest == digest(token)))
            await db.commit()
        response = Response(status_code=204)
        response.delete_cookie(COOKIE, path="/api", secure=secure_cookie, httponly=True, samesite="strict")
        return response

    @app.get("/api/subjects", response_model=list[SubjectView])
    async def list_subjects(operator: Current, db: Db):
        latest = select(consents).distinct(consents.c.subject_id).order_by(
            consents.c.subject_id, consents.c.granted_at.desc(), consents.c.id.desc()
        ).subquery()
        rows = await db.execute(visible_subjects(operator).add_columns(
            *(latest.c[column.name] for column in consents.c if column.name not in {"id", "subject_id"})
        ).outerjoin(latest, latest.c.subject_id == subjects.c.id).order_by(subjects.c.full_name, subjects.c.id))
        return [subject_view(row, row if row.granted_at else None) for row in rows]

    @app.post("/api/subjects", response_model=SubjectView, status_code=201)
    async def create_subject(data: SubjectInput, operator: Current, db: Db):
        email = data.email
        try:
            if settings.is_demo:
                if not DEMO_EMAIL.fullmatch(email):
                    raise ValueError
            else:
                email = normalize_email(EMAIL.validate_python(email))
        except (ValueError, ValidationError):
            detail = "Gunakan alamat sintetis @example.invalid." if settings.is_demo else "Masukkan alamat email yang valid."
            return problem(422, "Unprocessable Entity", "Periksa kembali isian.", errors={"email": [detail]})
        subject = (await db.execute(insert(subjects).values(
            id=uuid4(), owner_id=operator.id, full_name=data.full_name, email_normalized=email,
            handle=data.handle, is_demo=settings.is_demo,
        ).returning(subjects))).one()
        await db.commit()
        return subject_view(subject, None)

    @app.get("/api/subjects/{subject_id}", response_model=SubjectView)
    async def read_subject(subject_id: UUID, operator: Current, db: Db):
        subject = await get_subject(db, subject_id, operator)
        return subject_view(subject, await latest_consent(db, subject_id))

    @app.get("/api/subjects/{subject_id}/radar", response_model=RadarState)
    async def radar_state(subject_id: UUID, operator: Current, db: Db):
        await get_subject(db, subject_id, operator, lock=True)
        return await radar.state(db, subject_id)

    @app.post("/api/subjects/{subject_id}/scans", response_model=ScanState, status_code=202)
    async def start_scan(subject_id: UUID, operator: Current, db: Db, tasks: BackgroundTasks):
        await get_subject(db, subject_id, operator, lock=True)
        try:
            scan, created = await radar.start(db, subject_id)
        except ConsentStopped as exc:
            raise HTTPException(409, "Pemindaian memerlukan persetujuan aktif.") from exc
        if created:
            tasks.add_task(radar.run, scan.id, subject_id)
        return scan

    @app.post("/api/subjects/{subject_id}/invite", response_model=Delivery, status_code=202)
    async def invite(subject_id: UUID, operator: Current, db: Db):
        subject = await get_subject(db, subject_id, operator)
        event = await latest_consent(db, subject_id)
        if event and not event.revoked_at:
            raise HTTPException(409, "Subjek sudah memberikan persetujuan aktif.")
        return await send_proof(db, "grant", subject.email_normalized, subject_id, event.id if event else None)

    @app.post("/api/subjects/{subject_id}/withdraw", response_model=Delivery, status_code=202)
    async def request_withdrawal(subject_id: UUID, db: Db, operator: OptionalOperator):
        # Subject-facing entry point. Keep the response indistinguishable when no link can be sent.
        subject = (await db.execute(select(subjects).where(
            subjects.c.id == subject_id, subjects.c.is_demo == settings.is_demo,
        ))).one_or_none()
        if not subject or (settings.is_demo and (not operator or operator.id != subject.owner_id)):
            return Delivery()
        event = await latest_consent(db, subject_id)
        if not event or event.revoked_at:
            return Delivery()
        return await send_proof(db, "withdraw", subject.email_normalized, subject_id, event.id)

    @app.post("/api/proofs/inspect", response_model=ProofView)
    async def inspect_proof(data: ProofInput, db: Db, operator: OptionalOperator):
        proof, subject = await get_proof(db, data, operator)
        owner_email = await db.scalar(select(users.c.email_normalized).where(users.c.id == subject.owner_id)) if subject else None
        return ProofView(
            purpose=proof.purpose, subject_name=subject.full_name if subject else None,
            subject_handle=subject.handle if subject else None,
            operator_email=owner_email, notice_version=proof.notice_version, scope=proof.scope,
            gravatar_available=proof.purpose == "grant" and proof.notice_version == GRAVATAR_NOTICE_VERSION,
        )

    @app.post("/api/proofs/confirm", response_model=Confirmation)
    async def confirm_proof(data: ConfirmInput, db: Db, operator: OptionalOperator, request: Request, response: Response):
        proof, subject = await get_proof(db, data, operator, lock=True)
        now = datetime.now(UTC)
        if proof.expires_at <= now:
            raise expired()
        consume = update(challenges).where(challenges.c.id == proof.id)
        if data.purpose == "login":
            user_id = await db.scalar(pg_insert(users).values(
                id=uuid4(), email_normalized=proof.recipient, role="USER",
            ).on_conflict_do_update(
                index_elements=[users.c.email_normalized], set_={"email_normalized": proof.recipient},
            ).returning(users.c.id))
            await db.execute(consume.values(consumed_at=now))
            await start_session(db, request, response, user_id)
            return Confirmation(purpose="login", status="SIGNED_IN")

        event = await latest_consent(db, subject.id)
        if (event.id if event else None) != proof.expected_consent_id:
            raise expired()
        if data.purpose == "grant":
            if (
                proof.notice_version not in {NOTICE_VERSION, PREVIOUS_NOTICE_VERSION}
                or proof.scope != SCOPE or data.notice_version != proof.notice_version
            ):
                raise HTTPException(409, "Pemberitahuan consent berubah. Minta tautan baru.")
            if event and not event.revoked_at:
                raise expired()
            event_id = uuid4()
            await db.execute(insert(consents).values(
                id=event_id, subject_id=subject.id, notice_version=proof.notice_version, scope=proof.scope, granted_at=now,
                gravatar_opt_in=data.gravatar_opt_in,
            ))
        else:
            if not event or event.revoked_at:
                raise expired()
            event_id = event.id
            await db.execute(update(consents).where(consents.c.id == event_id).values(revoked_at=now))
        await db.execute(consume.values(consumed_at=now, result_consent_id=event_id))
        await db.commit()
        return Confirmation(
            purpose=data.purpose, status="GRANTED" if data.purpose == "grant" else "REVOKED",
            withdrawal_link=withdrawal_url(subject.id) if data.purpose == "grant" else None,
        )

    return app


def from_env() -> FastAPI:
    settings = Settings.from_env()
    return create_app(settings, None if settings.is_demo else SmtpMailer.from_env())
