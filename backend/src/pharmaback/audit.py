"""Append-only, hash-chained log of rejected attempts (design decision D4).

Each row's hash covers the previous row's hash, so editing, deleting or reordering a middle row is
detected by verify(). Deleting rows from the END is only detectable if the head (seq, hash) was
anchored elsewhere (for example on the ledger); pass it as expected_head."""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass

from sqlalchemy import insert, select, text
from sqlalchemy.exc import IntegrityError

from .db import metadata, rejected_attempts as T

GENESIS = "0" * 64
_FIELDS = ("seq", "ts", "actor_org", "actor_role", "action", "request_id", "request_hash", "reason_code", "detail")


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def row_digest(prev_hash: str, fields: dict) -> str:
    return sha256_hex(prev_hash + canonical({k: fields[k] for k in _FIELDS}))


@dataclass
class VerifyResult:
    ok: bool
    checked: int
    first_bad_seq: int | None = None
    reason: str = ""


class AuditLog:
    def __init__(self, engine):
        self.engine = engine
        metadata.create_all(engine, tables=[T])

    def append(self, *, ts: str, actor_org: str, actor_role: str, action: str, request_id: str,
               request_payload: dict, reason_code: str, detail: str) -> dict:
        request_hash = sha256_hex(canonical(request_payload))
        for _ in range(5):  # a concurrent writer may take our seq; retry with the new head
            try:
                with self.engine.begin() as conn:
                    if conn.dialect.name == "postgresql":  # serialize appenders; released when the transaction ends
                        conn.execute(text("SELECT pg_advisory_xact_lock(7283461)"))
                    last = conn.execute(select(T.c.seq, T.c.row_hash).order_by(T.c.seq.desc()).limit(1)).first()
                    seq, prev = (last.seq + 1, last.row_hash) if last else (1, GENESIS)
                    row = {"seq": seq, "ts": ts, "actor_org": actor_org, "actor_role": actor_role, "action": action,
                           "request_id": request_id, "request_hash": request_hash, "reason_code": reason_code, "detail": detail}
                    row["prev_hash"], row["row_hash"] = prev, row_digest(prev, row)
                    conn.execute(insert(T).values(**row))
                    return row
            except IntegrityError:
                continue
        raise RuntimeError("could not append to the audit log after retries")

    def head(self):
        with self.engine.connect() as conn:
            last = conn.execute(select(T.c.seq, T.c.row_hash).order_by(T.c.seq.desc()).limit(1)).first()
        return (last.seq, last.row_hash) if last else (0, GENESIS)

    def rows(self, limit: int = 100, offset: int = 0):
        with self.engine.connect() as conn:
            q = select(T).order_by(T.c.seq).limit(limit).offset(offset)
            return [dict(r._mapping) for r in conn.execute(q)]

    def verify(self, expected_head: tuple[int, str] | None = None) -> VerifyResult:
        prev, expect_seq, n = GENESIS, 1, 0
        with self.engine.connect() as conn:
            for r in conn.execute(select(T).order_by(T.c.seq)):
                row = dict(r._mapping)
                n += 1
                if row["seq"] != expect_seq:
                    return VerifyResult(False, n, row["seq"], f"sequence gap: expected {expect_seq}")
                if row["prev_hash"] != prev:
                    return VerifyResult(False, n, row["seq"], "prev_hash does not match the previous row")
                if row["row_hash"] != row_digest(prev, row):
                    return VerifyResult(False, n, row["seq"], "row content does not match its hash")
                prev, expect_seq = row["row_hash"], expect_seq + 1
        if expected_head is not None and (n, prev) != (expected_head[0], expected_head[1]):
            return VerifyResult(False, n, None, "head differs from the anchored head (rows removed or replaced at the end)")
        return VerifyResult(True, n)
