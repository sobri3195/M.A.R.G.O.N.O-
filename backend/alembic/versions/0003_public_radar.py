"""Track public scans, provenanced matches, and explicit Gravatar consent."""

from alembic import op
import sqlalchemy as sa

revision = "0003_public_radar"
down_revision = "0002_subject_consent"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("consent_events", sa.Column("gravatar_opt_in", sa.Boolean, nullable=False, server_default=sa.false()))
    op.add_column("scan_runs", sa.Column("status", sa.String(12), nullable=False, server_default="COMPLETED"))
    op.add_column("scan_runs", sa.Column("finished_at", sa.DateTime(timezone=True)))
    op.add_column("scan_runs", sa.Column("failure_reason", sa.String(32)))
    op.add_column("scan_runs", sa.Column("checked_count", sa.Integer, nullable=False, server_default="0"))
    op.add_column("scan_runs", sa.Column("uncertain_count", sa.Integer, nullable=False, server_default="0"))
    op.create_check_constraint(
        "ck_scan_status", "scan_runs", "status IN ('RUNNING', 'COMPLETED', 'FAILED', 'CANCELLED')"
    )
    op.create_index(
        "uq_scan_running_subject", "scan_runs", ["subject_id"], unique=True,
        postgresql_where=sa.text("status = 'RUNNING'"),
    )
    op.create_index("ix_scan_latest_subject", "scan_runs", ["subject_id", "started_at"])
    op.add_column("osint_records", sa.Column("candidate_source", sa.String(24)))
    op.add_column("osint_records", sa.Column("detection_reason", sa.String(32)))
    op.add_column("osint_records", sa.Column("observed_at", sa.DateTime(timezone=True)))
    op.add_column("probe_cache", sa.Column("reason", sa.String(32)))
    op.create_table(
        "probe_domain_budget",
        sa.Column("host", sa.String(255), primary_key=True),
        sa.Column("next_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("probe_domain_budget")
    op.drop_column("probe_cache", "reason")
    for column in ("observed_at", "detection_reason", "candidate_source"):
        op.drop_column("osint_records", column)
    op.drop_index("ix_scan_latest_subject", table_name="scan_runs")
    op.drop_index("uq_scan_running_subject", table_name="scan_runs")
    op.drop_constraint("ck_scan_status", "scan_runs", type_="check")
    for column in ("uncertain_count", "checked_count", "failure_reason", "finished_at", "status"):
        op.drop_column("scan_runs", column)
    op.drop_column("consent_events", "gravatar_opt_in")
