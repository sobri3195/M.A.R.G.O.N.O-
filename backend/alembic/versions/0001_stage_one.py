"""Create the initial consent, evidence, and reporting schema."""

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

revision = "0001_stage_one"
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "users",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("email_normalized", sa.String(320), nullable=False, unique=True),
        sa.Column("role", sa.String(8), nullable=False, server_default="USER"),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.CheckConstraint("role IN ('ADMIN', 'USER')", name="ck_users_role"),
    )
    op.create_table(
        "subjects",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("owner_id", sa.Uuid, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("full_name", sa.Text, nullable=False),
        sa.Column("email_normalized", sa.String(320), nullable=False),
        sa.Column("handle", sa.String(255)),
        sa.Column("is_demo", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )
    op.create_index("ix_subjects_owner", "subjects", ["owner_id"])
    op.create_table(
        "consent_events",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.Uuid, sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("notice_version", sa.Text, nullable=False),
        sa.Column("scope", sa.Text, nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True)),
        sa.UniqueConstraint("id", "subject_id", name="uq_consent_subject"),
        sa.CheckConstraint("revoked_at IS NULL OR revoked_at >= granted_at", name="ck_consent_time_order"),
        sa.CheckConstraint("length(trim(notice_version)) > 0 AND length(trim(scope)) > 0", name="ck_consent_notice_scope"),
    )
    op.create_index("ix_consent_subject_granted", "consent_events", ["subject_id", "granted_at"])
    op.create_table(
        "scan_runs",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("consent_id", sa.Uuid, nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "subject_id", name="uq_scan_subject"),
        sa.ForeignKeyConstraint(
            ["consent_id", "subject_id"], ["consent_events.id", "consent_events.subject_id"],
            name="fk_scan_consent_subject", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_scan_consent_subject", "scan_runs", ["consent_id", "subject_id"])
    op.create_table(
        "osint_records",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("scan_id", sa.Uuid, nullable=False),
        sa.Column("platform_key", sa.String(32), nullable=False),
        sa.Column("identifier", sa.String(255), nullable=False),
        sa.Column("profile_url", sa.Text, nullable=False),
        sa.Column("handle_similarity", sa.Numeric(5, 4)),
        sa.Column("status", sa.String(9), nullable=False, server_default="PENDING"),
        sa.Column("reviewed_by", sa.Uuid, sa.ForeignKey("users.id")),
        sa.Column("reviewed_at", sa.DateTime(timezone=True)),
        sa.Column("review_reason", sa.Text),
        sa.UniqueConstraint("subject_id", "platform_key", "identifier", name="uq_record_identity"),
        sa.UniqueConstraint("id", "subject_id", name="uq_record_subject"),
        sa.ForeignKeyConstraint(
            ["scan_id", "subject_id"], ["scan_runs.id", "scan_runs.subject_id"],
            name="fk_record_scan_subject", ondelete="CASCADE",
        ),
        sa.CheckConstraint("handle_similarity BETWEEN 0 AND 1", name="ck_record_similarity"),
        sa.CheckConstraint(
            "(status = 'PENDING' AND reviewed_by IS NULL AND reviewed_at IS NULL AND review_reason IS NULL) OR "
            "(status IN ('CONFIRMED', 'REJECTED') AND reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)",
            name="ck_record_review",
        ),
    )
    op.create_index("ix_record_subject_status", "osint_records", ["subject_id", "status"])
    op.create_index("ix_record_scan_subject", "osint_records", ["scan_id", "subject_id"])
    op.create_table(
        "record_evidence",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("record_id", sa.Uuid, nullable=False),
        sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("evidence_type", sa.Text, nullable=False),
        sa.Column("source_url", sa.Text, nullable=False),
        sa.Column("observed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.Column("data", JSONB, nullable=False),
        sa.UniqueConstraint("id", "subject_id", name="uq_evidence_subject"),
        sa.ForeignKeyConstraint(
            ["record_id", "subject_id"], ["osint_records.id", "osint_records.subject_id"],
            name="fk_evidence_record_subject", ondelete="CASCADE",
        ),
        sa.CheckConstraint("jsonb_typeof(data) = 'object'", name="ck_evidence_object"),
        sa.CheckConstraint("source_url LIKE 'https://%'", name="ck_evidence_https"),
    )
    op.create_index("ix_evidence_record_subject", "record_evidence", ["record_id", "subject_id"])
    op.create_table(
        "probe_cache",
        sa.Column("platform_key", sa.String(32), primary_key=True),
        sa.Column("probe_key_sha256", sa.String(64), primary_key=True),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("http_status", sa.SmallInteger),
        sa.Column("probed_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("probe_key_sha256 ~ '^[0-9a-f]{64}$'", name="ck_cache_sha256"),
        sa.CheckConstraint("outcome IN ('FOUND', 'NOT_FOUND', 'INDETERMINATE')", name="ck_cache_outcome"),
        sa.CheckConstraint("http_status BETWEEN 100 AND 599", name="ck_cache_http_status"),
        sa.CheckConstraint("expires_at = probed_at + interval '24 hours'", name="ck_cache_ttl"),
    )
    op.create_index("ix_probe_cache_expiry", "probe_cache", ["expires_at"])
    op.create_table(
        "keyword_rule_sets",
        sa.Column("version", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("label", sa.Text, nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True)),
        sa.CheckConstraint("version > 0", name="ck_rule_set_version"),
    )
    op.create_table(
        "keyword_rules",
        sa.Column("rule_set_version", sa.Integer, sa.ForeignKey("keyword_rule_sets.version"), primary_key=True),
        sa.Column("term_normalized", sa.Text, primary_key=True),
        sa.Column("topic", sa.Text, primary_key=True),
        sa.Column("weight", sa.Numeric(8, 4), nullable=False),
        sa.CheckConstraint("weight > 0 AND weight < 'Infinity'::numeric", name="ck_keyword_weight"),
        sa.CheckConstraint("length(trim(term_normalized)) > 0 AND length(trim(topic)) > 0", name="ck_keyword_text"),
    )
    op.create_table(
        "reports",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.Uuid, sa.ForeignKey("subjects.id", ondelete="CASCADE"), nullable=False),
        sa.Column("rule_set_version", sa.Integer, sa.ForeignKey("keyword_rule_sets.version"), nullable=False),
        sa.Column("method_version", sa.Text, nullable=False),
        sa.Column("timezone", sa.Text, nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("id", "subject_id", name="uq_report_subject"),
    )
    op.create_index("ix_reports_subject", "reports", ["subject_id"])
    op.create_table(
        "report_fields",
        sa.Column("report_id", sa.Uuid, primary_key=True),
        sa.Column("field_key", sa.Text, primary_key=True),
        sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("value", JSONB, nullable=False),
        sa.UniqueConstraint("report_id", "field_key", "subject_id", name="uq_field_subject"),
        sa.ForeignKeyConstraint(
            ["report_id", "subject_id"], ["reports.id", "reports.subject_id"],
            name="fk_field_report_subject", ondelete="CASCADE",
        ),
    )
    op.create_table(
        "report_field_sources",
        sa.Column("report_id", sa.Uuid, primary_key=True),
        sa.Column("field_key", sa.Text, primary_key=True),
        sa.Column("evidence_id", sa.Uuid, primary_key=True),
        sa.Column("subject_id", sa.Uuid, nullable=False),
        sa.Column("contribution", sa.Text, nullable=False),
        sa.ForeignKeyConstraint(
            ["report_id", "field_key", "subject_id"],
            ["report_fields.report_id", "report_fields.field_key", "report_fields.subject_id"],
            name="fk_source_field_subject", ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["evidence_id", "subject_id"], ["record_evidence.id", "record_evidence.subject_id"],
            name="fk_source_evidence_subject", ondelete="CASCADE",
        ),
    )
    op.create_index("ix_source_evidence_subject", "report_field_sources", ["evidence_id", "subject_id"])


def downgrade():
    for table in (
        "report_field_sources", "report_fields", "reports", "keyword_rules", "keyword_rule_sets",
        "probe_cache", "record_evidence", "osint_records", "scan_runs", "consent_events", "subjects", "users",
    ):
        op.drop_table(table)
