"""SQLAlchemy Core mappings for the columns accessed by the consent workflow."""

from sqlalchemy import Boolean, Column, DateTime, Integer, MetaData, Numeric, SmallInteger, String, Table, Text, Uuid, select
from sqlalchemy.dialects.postgresql import JSONB

metadata = MetaData()
timestamp = DateTime(timezone=True)

users = Table(
    "users", metadata, Column("id", Uuid, primary_key=True),
    Column("email_normalized", String(320)), Column("role", String(8)),
)
subjects = Table(
    "subjects", metadata, Column("id", Uuid, primary_key=True),
    Column("owner_id", Uuid), Column("full_name", Text), Column("email_normalized", String(320)),
    Column("handle", String(255)), Column("is_demo", Boolean),
)
consents = Table(
    "consent_events", metadata, Column("id", Uuid, primary_key=True),
    Column("subject_id", Uuid), Column("notice_version", Text), Column("scope", Text),
    Column("granted_at", timestamp), Column("revoked_at", timestamp),
    Column("gravatar_opt_in", Boolean),
)
challenges = Table(
    "email_challenges", metadata, Column("id", Uuid, primary_key=True),
    Column("token_digest", String(64)), Column("purpose", String(8)), Column("recipient", String(320)),
    Column("subject_id", Uuid), Column("expected_consent_id", Uuid), Column("result_consent_id", Uuid),
    Column("issued_at", timestamp), Column("expires_at", timestamp), Column("consumed_at", timestamp),
    Column("notice_version", Text), Column("scope", Text),
)
sessions = Table(
    "operator_sessions", metadata, Column("token_digest", String(64), primary_key=True),
    Column("user_id", Uuid), Column("is_demo", Boolean), Column("expires_at", timestamp),
)
scans = Table(
    "scan_runs", metadata, Column("id", Uuid, primary_key=True),
    Column("subject_id", Uuid), Column("consent_id", Uuid), Column("status", String(12)),
    Column("started_at", timestamp), Column("finished_at", timestamp), Column("failure_reason", String(32)),
    Column("checked_count", Integer), Column("uncertain_count", Integer),
)
records = Table(
    "osint_records", metadata, Column("id", Uuid, primary_key=True),
    Column("subject_id", Uuid), Column("scan_id", Uuid), Column("platform_key", String(32)),
    Column("identifier", String(255)), Column("profile_url", Text), Column("handle_similarity", Numeric(5, 4)),
    Column("status", String(9)), Column("candidate_source", String(24)),
    Column("detection_reason", String(32)), Column("observed_at", timestamp),
)
probe_cache = Table(
    "probe_cache", metadata,
    Column("platform_key", String(32), primary_key=True), Column("probe_key_sha256", String(64), primary_key=True),
    Column("outcome", String(16)), Column("http_status", SmallInteger), Column("reason", String(32)),
    Column("probed_at", timestamp), Column("expires_at", timestamp),
)
evidence = Table(
    "record_evidence", metadata, Column("id", Uuid, primary_key=True),
    Column("record_id", Uuid), Column("subject_id", Uuid), Column("evidence_type", Text),
    Column("source_url", Text), Column("observed_at", timestamp), Column("data", JSONB),
)
probe_budget = Table(
    "probe_domain_budget", metadata, Column("host", String(255), primary_key=True), Column("next_at", timestamp),
)


async def latest_consent(db, subject_id):
    return (await db.execute(
        select(consents).where(consents.c.subject_id == subject_id)
        .order_by(consents.c.granted_at.desc(), consents.c.id.desc()).limit(1)
    )).one_or_none()
