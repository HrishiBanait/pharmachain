"""Database-backed participant directory: organization (MSP ID) -> role. Read on every lookup, so changes apply immediately."""
from __future__ import annotations

import re

from sqlalchemy import Column, String, Table, insert, select, update

from .db import metadata

organizations = Table("organizations", metadata,
                      Column("org", String(64), primary_key=True), Column("role", String(32), nullable=False))
VALID_ROLES = ("manufacturer", "wholesaler", "distributor", "pharmacy", "auditor")
ORG_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


class DbDirectory:
    def __init__(self, engine, seed: dict | None = None):
        self.engine = engine
        metadata.create_all(engine, tables=[organizations])
        if seed and not self.all():
            for org, role in seed.items():
                self.set_role(org, role)

    def role_of(self, org: str):
        with self.engine.connect() as c:
            return c.execute(select(organizations.c.role).where(organizations.c.org == org)).scalar()

    def all(self) -> dict:
        with self.engine.connect() as c:
            return {r.org: r.role for r in c.execute(select(organizations))}

    def set_role(self, org: str, role: str) -> None:
        if not ORG_RE.match(org):
            raise ValueError("organization id must match [A-Za-z0-9._-]{1,64}")
        if role not in VALID_ROLES:
            raise ValueError(f"role must be one of {', '.join(VALID_ROLES)}")
        with self.engine.begin() as c:
            if c.execute(update(organizations).where(organizations.c.org == org).values(role=role)).rowcount == 0:
                c.execute(insert(organizations).values(org=org, role=role))
