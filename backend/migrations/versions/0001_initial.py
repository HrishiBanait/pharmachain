"""initial schema

Revision ID: 0001
Revises:
"""
import sqlalchemy as sa
from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "rejected_attempts",
        sa.Column("seq", sa.Integer(), autoincrement=False, nullable=False),
        sa.Column("ts", sa.String(40), nullable=False),
        sa.Column("actor_org", sa.String(64), nullable=False),
        sa.Column("actor_role", sa.String(32), nullable=False),
        sa.Column("action", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("request_hash", sa.String(64), nullable=False),
        sa.Column("reason_code", sa.String(64), nullable=False),
        sa.Column("detail", sa.Text(), nullable=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("row_hash", sa.String(64), nullable=False),
        sa.PrimaryKeyConstraint("seq"),
    )
    op.create_table(
        "risk_assessments",
        sa.Column("assessment_id", sa.String(64), nullable=False),
        sa.Column("request_id", sa.String(128), nullable=False),
        sa.Column("transfer_id", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("created_ts", sa.String(40), nullable=False),
        sa.Column("model_version", sa.String(64), nullable=False),
        sa.Column("risk_score", sa.Float(), nullable=True),
        sa.Column("predicted_class", sa.String(16), nullable=False),
        sa.Column("risk_band", sa.String(8), nullable=False),
        sa.Column("reason_codes", sa.JSON(), nullable=False),
        sa.Column("features", sa.JSON(), nullable=False),
        sa.Column("record_hash", sa.String(64), nullable=False),
        sa.Column("outcome", sa.String(16), nullable=False),
        sa.Column("review_status", sa.String(24), nullable=False),
        sa.Column("reviewer", sa.String(64), nullable=True),
        sa.Column("reviewed_ts", sa.String(40), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.PrimaryKeyConstraint("assessment_id"),
    )
    op.create_index("ix_risk_assessments_request_id", "risk_assessments", ["request_id"])
    op.create_table(
        "transfer_log",
        sa.Column("transfer_id", sa.String(64), nullable=False),
        sa.Column("ts", sa.String(40), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("from_org", sa.String(64), nullable=False),
        sa.Column("to_org", sa.String(64), nullable=False),
        sa.Column("from_role", sa.String(32), nullable=False),
        sa.Column("to_role", sa.String(32), nullable=False),
        sa.Column("qty", sa.Integer(), nullable=False),
        sa.Column("available_before", sa.Integer(), nullable=False),
        sa.Column("initial_qty", sa.Integer(), nullable=False),
        sa.Column("expiry_date", sa.String(10), nullable=False),
        sa.PrimaryKeyConstraint("transfer_id"),
    )
    op.create_table(
        "users",
        sa.Column("username", sa.String(64), nullable=False),
        sa.Column("org", sa.String(64), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.Column("password_hash", sa.String(256), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("created_ts", sa.String(40), nullable=False),
        sa.PrimaryKeyConstraint("username"),
    )
    op.create_table(
        "serials",
        sa.Column("serial_hash", sa.String(64), nullable=False),
        sa.Column("batch_id", sa.String(64), nullable=False),
        sa.Column("created_by", sa.String(64), nullable=False),
        sa.Column("created_ts", sa.String(40), nullable=False),
        sa.Column("first_scan_ts", sa.String(40), nullable=True),
        sa.Column("last_scan_ts", sa.String(40), nullable=True),
        sa.Column("scan_count", sa.Integer(), nullable=False),
        sa.Column("duplicate_flag", sa.Boolean(), nullable=False),
        sa.PrimaryKeyConstraint("serial_hash"),
    )
    op.create_index("ix_serials_batch_id", "serials", ["batch_id"])
    op.create_table(
        "organizations",
        sa.Column("org", sa.String(64), nullable=False),
        sa.Column("role", sa.String(32), nullable=False),
        sa.PrimaryKeyConstraint("org"),
    )


def downgrade() -> None:
    op.drop_table("organizations")
    op.drop_index("ix_serials_batch_id", table_name="serials")
    op.drop_table("serials")
    op.drop_table("users")
    op.drop_table("transfer_log")
    op.drop_index("ix_risk_assessments_request_id", table_name="risk_assessments")
    op.drop_table("risk_assessments")
    op.drop_table("rejected_attempts")
