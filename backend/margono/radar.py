"""Run an authorized scan and commit matches under the same consent grant."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from typing import Literal
from uuid import UUID, uuid4

from pydantic import BaseModel
from sqlalchemy import insert, select, update
from sqlalchemy.dialects.postgresql import insert as pg_insert

from .contracts import GRAVATAR_NOTICE_VERSION, SCOPE
from .matcher import Match
from .platforms import REGISTRY
from .probes import Candidate, Observation, ProbeClient, candidates_for
from .storage import evidence, latest_consent, probe_cache, records, scans, subjects


SCAN_LIMIT = 160
ABANDONED_AFTER = timedelta(minutes=3)
CACHE_TTL = timedelta(hours=24)
logger = logging.getLogger(__name__)


class ConsentStopped(Exception):
    """The consent that authorized this scan is no longer active."""


class ScanState(BaseModel):
    id: UUID
    status: Literal["RUNNING", "COMPLETED", "FAILED", "CANCELLED"]
    checked_count: int
    uncertain_count: int
    failure_reason: str | None


class Finding(BaseModel):
    id: UUID
    platform_key: str
    platform_name: str
    identifier: str
    profile_url: str | None
    handle_similarity: float | None
    status: Literal["PENDING", "CONFIRMED", "REJECTED"]
    candidate_source: str | None
    detection_reason: str | None
    observed_at: datetime | None


class RadarState(BaseModel):
    scan: ScanState | None
    findings: list[Finding]
    consent_active: bool


def active(event) -> bool:
    return bool(event and not event.revoked_at and event.scope == SCOPE)


def can_use_gravatar(event) -> bool:
    return active(event) and event.notice_version == GRAVATAR_NOTICE_VERSION and event.gravatar_opt_in


def scan_state(row) -> ScanState:
    state = ScanState.model_validate(row._mapping)
    if state.status == "RUNNING" and row.started_at < datetime.now(UTC) - ABANDONED_AFTER:
        return state.model_copy(update={"status": "FAILED", "failure_reason": "interrupted"})
    return state


class Radar:
    def __init__(self, sessions, client: ProbeClient, *, demo: bool):
        self.sessions = sessions
        self.client = client
        self.demo = demo

    async def start(self, db, subject_id: UUID):
        """Called with the authorized subject locked."""
        event = await latest_consent(db, subject_id)
        if not active(event):
            raise ConsentStopped
        now = datetime.now(UTC)
        running = (await db.execute(select(scans).where(
            scans.c.subject_id == subject_id, scans.c.status == "RUNNING",
        ))).one_or_none()
        if running:
            if running.consent_id == event.id and scan_state(running).status == "RUNNING":
                return scan_state(running), False
            status = "FAILED" if running.consent_id == event.id else "CANCELLED"
            reason = "interrupted" if status == "FAILED" else "consent_inactive"
            await self.finish(db, running.id, status, reason)
        row = (await db.execute(insert(scans).values(
            id=uuid4(), subject_id=subject_id, consent_id=event.id, started_at=now, status="RUNNING",
        ).returning(scans))).one()
        await db.commit()
        return scan_state(row), True

    async def state(self, db, subject_id: UUID) -> RadarState:
        event = await latest_consent(db, subject_id)
        row = (await db.execute(select(scans).where(scans.c.subject_id == subject_id)
            .order_by(scans.c.started_at.desc(), scans.c.id.desc()).limit(1))).one_or_none()
        state = scan_state(row) if row else None
        if not active(event):
            if state and state.status == "RUNNING":
                state = state.model_copy(update={"status": "CANCELLED", "failure_reason": "consent_inactive"})
            return RadarState(scan=state, findings=[], consent_active=False)
        query = select(records).where(records.c.subject_id == subject_id)
        if not can_use_gravatar(event):
            query = query.where(records.c.platform_key != "gravatar")
        findings = []
        for row in await db.execute(query.order_by(records.c.platform_key, records.c.identifier)):
            platform = REGISTRY.get(row.platform_key)
            public_url = None
            if platform and not self.demo and platform.key != "gravatar":
                try:
                    canonical = platform.profile_url(row.identifier)
                except ValueError:
                    canonical = None
                if canonical == row.profile_url:
                    public_url = canonical
            finding = Finding.model_validate({
                **row._mapping, "platform_name": platform.name if platform else row.platform_key,
                "profile_url": public_url,
                "identifier": "Hash email" if row.platform_key == "gravatar" else row.identifier,
            })
            findings.append(finding)
        return RadarState(scan=state, findings=findings, consent_active=True)

    async def assert_consent(self, db, subject_id: UUID, consent_id: UUID, *, lock=False):
        if lock:
            await db.execute(select(subjects.c.id).where(subjects.c.id == subject_id).with_for_update())
        event = await latest_consent(db, subject_id)
        if not active(event) or event.id != consent_id:
            raise ConsentStopped
        return event

    async def finish(self, db, scan_id, status, reason=None, *, checked=0, uncertain=0):
        await db.execute(update(scans).where(scans.c.id == scan_id, scans.c.status == "RUNNING").values(
            status=status, checked_count=checked, uncertain_count=uncertain, failure_reason=reason,
            finished_at=datetime.now(UTC),
        ))

    async def observe(self, candidate: Candidate, subject_id: UUID, consent_id: UUID) -> Observation:
        async def guard():
            async with self.sessions() as db:
                await self.assert_consent(db, subject_id, consent_id)

        key = candidate.cache_key(self.demo)
        async with self.sessions() as db:
            await self.assert_consent(db, subject_id, consent_id, lock=True)
            cached = (await db.execute(select(probe_cache).where(
                probe_cache.c.platform_key == candidate.platform.key, probe_cache.c.probe_key_sha256 == key,
                probe_cache.c.outcome.in_(("FOUND", "NOT_FOUND")), probe_cache.c.reason.is_not(None),
                probe_cache.c.expires_at > datetime.now(UTC),
            ))).one_or_none()
        if cached:
            return Observation(Match(cached.outcome, cached.reason, cached.http_status), cached.probed_at)
        observation = await self.client.probe(candidate, guard)
        if observation.match.outcome == "INDETERMINATE":
            return observation
        async with self.sessions.begin() as db:
            await self.assert_consent(db, subject_id, consent_id, lock=True)
            values = {
                "outcome": observation.match.outcome, "reason": observation.match.reason,
                "http_status": observation.match.status, "probed_at": observation.observed_at,
                "expires_at": observation.observed_at + CACHE_TTL,
            }
            statement = pg_insert(probe_cache).values(platform_key=candidate.platform.key, probe_key_sha256=key, **values)
            await db.execute(statement.on_conflict_do_update(
                index_elements=[probe_cache.c.platform_key, probe_cache.c.probe_key_sha256], set_=values,
                where=probe_cache.c.probed_at <= statement.excluded.probed_at,
            ))
        return observation

    async def collect(self, groups, subject_id, consent_id):
        async def platform_group(candidates):
            return [(candidate, await self.observe(candidate, subject_id, consent_id)) for candidate in candidates]

        tasks = [asyncio.create_task(platform_group(group)) for group in groups]
        try:
            grouped = await asyncio.gather(*tasks)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
        return [item for group in grouped for item in group]

    async def save(self, db, scan_id, subject_id, results):
        for candidate, hit in results:
            if hit.match.outcome != "FOUND":
                continue
            record_id = await db.scalar(pg_insert(records).values(
                id=uuid4(), subject_id=subject_id, scan_id=scan_id, platform_key=candidate.platform.key,
                identifier=candidate.identifier, profile_url=candidate.url, handle_similarity=candidate.similarity,
                status="PENDING", candidate_source=candidate.source,
                detection_reason=hit.match.reason, observed_at=hit.observed_at,
            ).on_conflict_do_nothing(
                index_elements=[records.c.subject_id, records.c.platform_key, records.c.identifier],
            ).returning(records.c.id))
            if record_id:
                await db.execute(insert(evidence).values(
                    id=uuid4(), record_id=record_id, subject_id=subject_id, evidence_type="profile_probe",
                    source_url=candidate.url, observed_at=hit.observed_at,
                    data={"source": candidate.source, "reason": hit.match.reason, "http_status": hit.match.status},
                ))
        await self.finish(db, scan_id, "COMPLETED", checked=len(results),
                          uncertain=sum(hit.match.outcome == "INDETERMINATE" for _, hit in results))

    async def run(self, scan_id: UUID, subject_id: UUID):
        try:
            async with self.sessions() as db:
                scan = (await db.execute(select(scans).where(
                    scans.c.id == scan_id, scans.c.subject_id == subject_id, scans.c.status == "RUNNING",
                ))).one_or_none()
                if not scan:
                    return
                event = await self.assert_consent(db, subject_id, scan.consent_id)
                subject = (await db.execute(select(subjects).where(subjects.c.id == subject_id))).one()
            deadline = scan.started_at + timedelta(seconds=SCAN_LIMIT)
            remaining = (deadline - datetime.now(UTC)).total_seconds()
            if remaining <= 0:
                raise TimeoutError
            async with asyncio.timeout(remaining):
                groups = candidates_for(subject.full_name, subject.handle,
                                        subject.email_normalized if can_use_gravatar(event) else None)
                results = await self.collect(groups, subject_id, scan.consent_id)
                async with self.sessions.begin() as db:
                    await self.assert_consent(db, subject_id, scan.consent_id, lock=True)
                    running = await db.scalar(select(scans.c.status).where(scans.c.id == scan_id))
                    if running != "RUNNING":
                        return
                    await self.save(db, scan_id, subject_id, results)
            return
        except ConsentStopped:
            status, reason = "CANCELLED", "consent_inactive"
        except TimeoutError:
            status, reason = "FAILED", "deadline"
        except Exception as exc:
            logger.error("Radar scan %s failed: %s", scan_id, type(exc).__name__)
            status, reason = "FAILED", "scan_error"
        async with self.sessions.begin() as db:
            await self.finish(db, scan_id, status, reason)
