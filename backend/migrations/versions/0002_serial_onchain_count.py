"""duplicate-scan flags recorded on the ledger

Revision ID: 0002
Revises: 0001
"""
import sqlalchemy as sa
from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("serials", sa.Column("onchain_scan_count", sa.Integer(), nullable=False, server_default="0"))


def downgrade() -> None:
    with op.batch_alter_table("serials") as batch:
        batch.drop_column("onchain_scan_count")
