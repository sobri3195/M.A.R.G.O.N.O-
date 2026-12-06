"""Persist email proofs and operator sessions."""

from alembic import op
import sqlalchemy as sa

revision = "0002_subject_consent"
down_revision = "0001_stage_one"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "email_challenges",
        sa.Column("id", sa.Uuid, primary_key=True),
        sa.Column("token_digest", sa.String(64), nullable=False, unique=True),
        sa.Column("purpose", sa.String(8), nullable=False),
        sa.Column("recipient", sa.String(320), nullable=False),
        sa.Column("subject_id", sa.Uuid, sa.ForeignKey("subjects.id", ondelete="CASCADE")),
        sa.Column("expected_consent_id", sa.Uuid, sa.ForeignKey("consent_events.id", ondelete="CASCADE")),
        sa.Column("result_consent_id", sa.Uuid, sa.ForeignKey("consent_events.id", ondelete="CASCADE")),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consumed_at", sa.DateTime(timezone=True)),
        sa.Column("notice_version", sa.Text),
        sa.Column("scope", sa.Text),
        sa.CheckConstraint(
            "(purpose = 'login' AND subject_id IS NULL AND notice_version IS NULL AND scope IS NULL) OR "
            "(purpose = 'grant' AND subject_id IS NOT NULL AND notice_version IS NOT NULL AND scope IS NOT NULL) OR "
            "(purpose = 'withdraw' AND subject_id IS NOT NULL AND expected_consent_id IS NOT NULL "
            "AND notice_version IS NULL AND scope IS NULL)",
            name="ck_challenge_purpose",
        ),
        sa.CheckConstraint("expires_at > issued_at", name="ck_challenge_window"),
    )
    op.create_index("ix_challenge_delivery", "email_challenges", ["recipient", "issued_at"])
    op.create_index("ix_challenge_subject", "email_challenges", ["subject_id"])
    op.create_table(
        "operator_sessions",
        sa.Column("token_digest", sa.String(64), primary_key=True),
        sa.Column("user_id", sa.Uuid, sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("is_demo", sa.Boolean, nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_session_expiry", "operator_sessions", ["expires_at"])


def downgrade():
    op.drop_table("operator_sessions")
    op.drop_table("email_challenges")
