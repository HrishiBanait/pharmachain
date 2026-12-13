"""Off-chain tables (PostgreSQL in deployment, SQLite in tests). Timestamps are ISO-8601 UTC strings."""
from __future__ import annotations

from sqlalchemy import JSON, Column, Float, Integer, MetaData, String, Table, Text

metadata = MetaData()

rejected_attempts = Table(
    "rejected_attempts", metadata,
    Column("seq", Integer, primary_key=True, autoincrement=False),
    Column("ts", String(40), nullable=False),
    Column("actor_org", String(64), nullable=False),
    Column("actor_role", String(32), nullable=False),
    Column("action", String(64), nullable=False),
    Column("request_id", String(128), nullable=False),
    Column("request_hash", String(64), nullable=False),
    Column("reason_code", String(64), nullable=False),
    Column("detail", Text, nullable=False),
    Column("prev_hash", String(64), nullable=False),
    Column("row_hash", String(64), nullable=False),
)

risk_assessments = Table(
    "risk_assessments", metadata,
    Column("assessment_id", String(64), primary_key=True),
    Column("request_id", String(128), nullable=False, index=True),
    Column("transfer_id", String(64), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("created_ts", String(40), nullable=False),
    Column("model_version", String(64), nullable=False),
    Column("risk_score", Float, nullable=True),
    Column("predicted_class", String(16), nullable=False),
    Column("risk_band", String(8), nullable=False),
    Column("reason_codes", JSON, nullable=False),
    Column("features", JSON, nullable=False),
    Column("record_hash", String(64), nullable=False),
    Column("outcome", String(16), nullable=False),          # COMMITTED | REJECTED
    Column("review_status", String(24), nullable=False),    # NONE | PENDING_REVIEW | CLEARED | ESCALATED
    Column("reviewer", String(64), nullable=True),
    Column("reviewed_ts", String(40), nullable=True),
    Column("review_note", Text, nullable=True),
)

# Committed transfers, kept so the live feature state can be rebuilt after a restart.
transfer_log = Table(
    "transfer_log", metadata,
    Column("transfer_id", String(64), primary_key=True),
    Column("ts", String(40), nullable=False),
    Column("batch_id", String(64), nullable=False),
    Column("from_org", String(64), nullable=False),
    Column("to_org", String(64), nullable=False),
    Column("from_role", String(32), nullable=False),
    Column("to_role", String(32), nullable=False),
    Column("qty", Integer, nullable=False),
    Column("available_before", Integer, nullable=False),
    Column("initial_qty", Integer, nullable=False),
    Column("expiry_date", String(10), nullable=False),
)
