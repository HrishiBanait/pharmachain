# ADR-0010: PostgreSQL and schema migrations

- Production database: PostgreSQL (driver psycopg 3, URL `postgresql+psycopg://...`). SQLite stays for tests and quick local runs.
- Schema changes go through Alembic (`backend/migrations`). Revision 0001 is hand-written DDL, not `create_all`, so later model
  changes cannot silently alter what 0001 creates. A test compares the migrated schema with the SQLAlchemy models.
- The backend and CLI refuse a non-SQLite database that is not at the latest revision (escape hatch for emergencies only:
  PHARMACHAIN_SKIP_MIGRATION_CHECK=1).
- Audit-log appends take a transaction-scoped PostgreSQL advisory lock, so concurrent writers queue instead of colliding on the sequence number.
- PostgreSQL-specific tests need TEST_DATABASE_URL pointing at a dedicated database whose name contains "test"; they WIPE it.
- Not yet done: backups and retention jobs, connection-pool tuning, running the benchmark workloads on PostgreSQL.
