"""Off-chain document integrity: the ledger stores only the SHA-256 of a batch's supporting document (batch.docHash);
this endpoint hashes an uploaded document and compares it with that value. Nothing is stored."""
from __future__ import annotations

import hashlib
import hmac
import re

from fastapi import APIRouter, HTTPException, Request

from .bridge import LedgerRejection

MAX_BYTES = 10 * 1024 * 1024
BATCH_RE = re.compile(r"^[A-Za-z0-9._-]{1,64}$")


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def document_router(bridge, max_bytes: int = MAX_BYTES) -> APIRouter:
    router = APIRouter()

    @router.post("/batches/{batch_id}/document/verify")
    async def verify_document(batch_id: str, request: Request):
        """Public. Body: the raw document bytes. Compares their SHA-256 with the hash registered on the ledger."""
        if not BATCH_RE.match(batch_id):
            raise HTTPException(400, "malformed batch id")
        declared = request.headers.get("content-length", "")
        if declared.isdigit() and int(declared) > max_bytes:
            raise HTTPException(413, "document too large")
        h, total = hashlib.sha256(), 0
        async for chunk in request.stream():
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(413, "document too large")
            h.update(chunk)
        if total == 0:
            raise HTTPException(400, "empty document")
        try:
            v = bridge.verify_identifier(batch_id)
        except LedgerRejection as e:
            raise HTTPException(404 if e.code == "ERR_NOT_FOUND" else 400, {"code": e.code})
        registered = (v["batch"].get("docHash") or "").lower()
        if not registered:
            raise HTTPException(409, "no document hash is registered for this batch")
        computed = h.hexdigest()
        return {"batch_id": batch_id, "match": hmac.compare_digest(computed, registered),
                "computed_sha256": computed, "registered_sha256": registered}

    return router
