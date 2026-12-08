"""Share outbound request spacing and platform cooldowns across workers."""

import asyncio
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from .platforms import Platform
from .probes import Guard, ProbeUnavailable
from .storage import probe_budget


class DomainBudget:
    def __init__(self, session_factory, *, max_wait=25.0):
        self.sessions = session_factory
        self.max_wait = max_wait

    async def acquire(self, platform: Platform, guard: Guard, crawl_delay: float = 0):
        deadline = datetime.now(UTC) + timedelta(seconds=self.max_wait)
        spacing = timedelta(seconds=max(60 / platform.requests_per_minute, crawl_delay))
        while True:
            await guard()
            async with self.sessions.begin() as db:
                available = func.clock_timestamp() + spacing
                claim = insert(probe_budget).values(host=platform.host, next_at=available)
                granted = await db.scalar(claim.on_conflict_do_update(
                    index_elements=[probe_budget.c.host], set_={"next_at": available},
                    where=probe_budget.c.next_at <= func.clock_timestamp(),
                ).returning(probe_budget.c.next_at))
                if granted:
                    return
                next_at = await db.scalar(select(probe_budget.c.next_at).where(probe_budget.c.host == platform.host))
            now = datetime.now(UTC)
            if next_at > deadline or now >= deadline:
                raise ProbeUnavailable("domain_cooldown")
            await asyncio.sleep(max(0, min(0.5, (next_at - now).total_seconds())))

    async def defer(self, host: str, until: datetime):
        async with self.sessions.begin() as db:
            claim = insert(probe_budget).values(host=host, next_at=until)
            await db.execute(claim.on_conflict_do_update(
                index_elements=[probe_budget.c.host], set_={"next_at": func.greatest(probe_budget.c.next_at, until)},
            ))
