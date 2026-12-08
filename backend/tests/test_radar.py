import asyncio
import os
from datetime import UTC, datetime, timedelta
from uuid import uuid4

import httpx
import pytest
from sqlalchemy import delete, insert, select, text, update
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from margono.contracts import GRAVATAR_NOTICE_VERSION, PREVIOUS_NOTICE_VERSION, SCOPE
from margono.platforms import REGISTRY
from margono.probe_budget import DomainBudget
from margono.probes import DemoGate, ProbeClient, ProbeUnavailable, candidates_for, demo_response
from margono.radar import ABANDONED_AFTER, ConsentStopped, Radar
from margono.storage import consents, evidence, probe_budget, probe_cache, records, scans, subjects, users


pytestmark = pytest.mark.skipif(not os.getenv("DATABASE_URL"), reason="Requires migrated disposable PostgreSQL")


async def seed(sessions, *, opt_in=False, version=PREVIOUS_NOTICE_VERSION, demo=True):
    subject_id, consent_id, owner = uuid4(), uuid4(), uuid4()
    tag = uuid4().hex[:8]
    async with sessions.begin() as db:
        await db.execute(insert(users).values(id=owner, email_normalized=f"{tag}-owner@example.invalid"))
        await db.execute(insert(subjects).values(
            id=subject_id, owner_id=owner, full_name=f"Contoh {tag}",
            email_normalized=f"{tag}@example.invalid", handle=f"test{tag}", is_demo=demo,
        ))
        await db.execute(insert(consents).values(
            id=consent_id, subject_id=subject_id, notice_version=version, scope=SCOPE,
            granted_at=datetime.now(UTC) - timedelta(minutes=1), gravatar_opt_in=opt_in,
        ))
    return subject_id, consent_id, owner


async def start(radar, sessions, subject_id):
    async with sessions() as db:
        await db.execute(select(subjects.c.id).where(subjects.c.id == subject_id).with_for_update())
        return await radar.start(db, subject_id)


async def fixture_run(work):
    engine = create_async_engine(os.environ["DATABASE_URL"], hide_parameters=True)
    try:
        await work(async_sessionmaker(engine))
    finally:
        await engine.dispose()


def test_rescan_uses_fresh_cache_reprobes_after_expiry_and_preserves_review(monkeypatch):
    monkeypatch.setattr("margono.probes.PLATFORMS", (REGISTRY["github"],))

    async def verify(sessions):
        requested = []

        def respond(request):
            requested.append(request.url.path)
            return demo_response(request)

        client = ProbeClient(DemoGate(), httpx.MockTransport(respond))
        radar = Radar(sessions, client, demo=True)
        try:
            subject, consent, owner = await seed(sessions)
            first, created = await start(radar, sessions, subject)
            assert created
            duplicate, created = await start(radar, sessions, subject)
            assert not created and duplicate.id == first.id
            await radar.run(first.id, subject)
            async with sessions.begin() as db:
                state = await radar.state(db, subject)
                assert state.scan.status == "COMPLETED"
                assert len(state.findings) == 2
                assert {finding.status for finding in state.findings} == {"PENDING"}
                assert all(finding.observed_at and finding.detection_reason == "profile_metadata" for finding in state.findings)
                assert not any(finding.profile_url for finding in state.findings)
                candidate = next(finding for finding in state.findings if finding.candidate_source == "submitted")
                provenance = (await db.execute(select(evidence).where(evidence.c.record_id == candidate.id))).one()
                assert provenance.data["source"] == "submitted"
                assert provenance.source_url.endswith(candidate.identifier)
                await db.execute(text(
                    "UPDATE osint_records SET status='CONFIRMED', reviewed_by=:owner, reviewed_at=now() WHERE id=:id"
                ), {"owner": owner, "id": candidate.id})
            request_count = len(requested)
            second, _ = await start(radar, sessions, subject)
            await radar.run(second.id, subject)
            assert len(requested) == request_count
            async with sessions.begin() as db:
                state = await radar.state(db, subject)
                assert len(state.findings) == 2
                assert next(finding for finding in state.findings if finding.id == candidate.id).status == "CONFIRMED"
                assert await db.scalar(select(scans.c.consent_id).where(scans.c.id == second.id)) == consent
                sub = (await db.execute(select(subjects).where(subjects.c.id == subject))).one()
                submitted = candidates_for(sub.full_name, sub.handle, None)[0][0]
                past = datetime.now(UTC) - timedelta(hours=25)
                await db.execute(update(probe_cache).where(
                    probe_cache.c.probe_key_sha256 == submitted.cache_key(True)
                ).values(probed_at=past, expires_at=past + timedelta(hours=24)))
            third, _ = await start(radar, sessions, subject)
            await radar.run(third.id, subject)
            assert len(requested) == request_count + 1
        finally:
            await client.close()

    asyncio.run(fixture_run(verify))


def test_revocation_during_probe_stops_requests_cache_and_records(monkeypatch):
    monkeypatch.setattr("margono.probes.PLATFORMS", (REGISTRY["github"],))

    async def verify(sessions):
        subject, consent, _ = await seed(sessions)
        requested = []

        async def respond(request):
            requested.append(request.url.path)
            if request.url.path != "/robots.txt":
                async with sessions.begin() as db:
                    await db.execute(select(subjects.c.id).where(subjects.c.id == subject).with_for_update())
                    await db.execute(update(consents).where(consents.c.id == consent).values(revoked_at=datetime.now(UTC)))
            return demo_response(request)

        client = ProbeClient(DemoGate(), httpx.MockTransport(respond))
        radar = Radar(sessions, client, demo=True)
        try:
            scan, _ = await start(radar, sessions, subject)
            await radar.run(scan.id, subject)
            assert len(requested) == 2
            async with sessions() as db:
                state = await radar.state(db, subject)
                assert state.scan.status == "CANCELLED"
                assert not state.consent_active
                assert not state.findings
                assert not await db.scalar(select(records.c.id).where(records.c.subject_id == subject))
                sub = (await db.execute(select(subjects).where(subjects.c.id == subject))).one()
                candidate = candidates_for(sub.full_name, sub.handle, None)[0][0]
                assert not await db.scalar(select(probe_cache.c.outcome).where(
                    probe_cache.c.probe_key_sha256 == candidate.cache_key(True)
                ))
            with pytest.raises(ConsentStopped):
                await radar.observe(candidate, subject, consent)
            with pytest.raises(ConsentStopped):
                await start(radar, sessions, subject)
            assert len(requested) == 2
        finally:
            await client.close()

    asyncio.run(fixture_run(verify))


@pytest.mark.parametrize(("version", "enabled", "expected"), [
    (PREVIOUS_NOTICE_VERSION, False, False),
    (GRAVATAR_NOTICE_VERSION, False, False),
    (GRAVATAR_NOTICE_VERSION, True, True),
])
def test_gravatar_requires_specific_notice_and_opt_in(monkeypatch, version, enabled, expected):
    monkeypatch.setattr("margono.probes.PLATFORMS", ())

    async def verify(sessions):
        subject, _, _ = await seed(sessions, opt_in=enabled, version=version)
        avatar_paths = []

        def respond(request):
            assert request.url.host == "gravatar.com"
            assert b"@" not in request.url.raw_path
            if request.url.path.startswith("/avatar/"):
                avatar_paths.append(request.url.raw_path)
            return demo_response(request)

        client = ProbeClient(DemoGate(), httpx.MockTransport(respond))
        radar = Radar(sessions, client, demo=True)
        try:
            scan, _ = await start(radar, sessions, subject)
            await radar.run(scan.id, subject)
            async with sessions() as db:
                state = await radar.state(db, subject)
                assert state.scan.status == "COMPLETED"
                assert bool(state.findings) is expected
                assert bool(avatar_paths) is expected
                if expected:
                    assert avatar_paths[0].endswith(b"?d=404")
                    assert state.findings[0].identifier == "Hash email"
                    assert state.findings[0].profile_url is None
        finally:
            await client.close()

    asyncio.run(fixture_run(verify))


def test_interrupted_scan_can_be_replaced_and_worker_failure_is_reported():
    async def verify(sessions):
        subject, _, _ = await seed(sessions)
        attempts = []

        def respond(request):
            attempts.append(request)
            raise RuntimeError("fixture worker failure")

        client = ProbeClient(DemoGate(), httpx.MockTransport(respond))
        radar = Radar(sessions, client, demo=True)
        try:
            first, _ = await start(radar, sessions, subject)
            async with sessions.begin() as db:
                await db.execute(update(scans).where(scans.c.id == first.id).values(
                    started_at=datetime.now(UTC) - ABANDONED_AFTER - timedelta(seconds=1),
                ))
                assert (await radar.state(db, subject)).scan.failure_reason == "interrupted"
            second, created = await start(radar, sessions, subject)
            assert created and second.id != first.id
            await radar.run(first.id, subject)
            assert not attempts
            await radar.run(second.id, subject)
            async with sessions() as db:
                state = await radar.state(db, subject)
                assert state.scan.status == "FAILED"
                assert state.scan.failure_reason == "scan_error"
        finally:
            await client.close()

    asyncio.run(fixture_run(verify))


def test_public_radar_discloses_only_registry_profile_links(monkeypatch):
    monkeypatch.setattr("margono.probes.PLATFORMS", (REGISTRY["github"],))

    async def verify(sessions):
        subject, _, _ = await seed(sessions, demo=False)
        client = ProbeClient(DemoGate(), httpx.MockTransport(demo_response))
        radar = Radar(sessions, client, demo=False)
        try:
            scan, _ = await start(radar, sessions, subject)
            await radar.run(scan.id, subject)
            async with sessions.begin() as db:
                state = await radar.state(db, subject)
                assert state.findings
                assert all(item.profile_url.startswith("https://github.com/") for item in state.findings)
                await db.execute(update(records).where(records.c.subject_id == subject)
                                 .values(profile_url="https://example.invalid/unrelated"))
                state = await radar.state(db, subject)
                assert all(item.profile_url is None for item in state.findings)
        finally:
            await client.close()

    asyncio.run(fixture_run(verify))


def test_domain_budget_coordinates_two_workers_and_respects_retry_after():
    async def verify(sessions):
        platform = REGISTRY["github"].model_copy(update={"host": f"{uuid4().hex}.example.invalid"})
        worker_a = DomainBudget(sessions, max_wait=.1)
        worker_b = DomainBudget(sessions, max_wait=.1)

        async def guard():
            pass

        try:
            results = await asyncio.gather(worker_a.acquire(platform, guard), worker_b.acquire(platform, guard),
                                           return_exceptions=True)
            assert sum(result is None for result in results) == 1
            assert any(isinstance(result, ProbeUnavailable) and str(result) == "domain_cooldown" for result in results)
            until = datetime.now(UTC) + timedelta(minutes=1)
            await worker_a.defer(platform.host, until)
            await worker_b.defer(platform.host, datetime.now(UTC))
            async with sessions() as db:
                next_at = await db.scalar(select(probe_budget.c.next_at).where(probe_budget.c.host == platform.host))
            assert next_at == until
            with pytest.raises(ProbeUnavailable, match="domain_cooldown"):
                await worker_b.acquire(platform, guard)
        finally:
            async with sessions.begin() as db:
                await db.execute(delete(probe_budget).where(probe_budget.c.host == platform.host))

    asyncio.run(fixture_run(verify))
