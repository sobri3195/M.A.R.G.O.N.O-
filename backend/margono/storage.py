"""SQLAlchemy Core mappings for the columns accessed by the consent workflow."""

from sqlalchemy import Boolean, Column, DateTime, MetaData, String, Table, Text, Uuid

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
