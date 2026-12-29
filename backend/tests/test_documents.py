import hashlib

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from fakes import FakeBridge
from pharmaback.documents import document_router

DOC = b"certificate of analysis, batch B1, assay 99.8%"
SHA = hashlib.sha256(DOC).hexdigest()


def client(doc_hash=SHA, max_bytes=1024):
    bridge = FakeBridge()
    bridge.add_batch("B1", "MfrOrg", 100)
    if doc_hash:
        bridge.batches["B1"]["docHash"] = doc_hash
    app = FastAPI()
    app.include_router(document_router(bridge, max_bytes=max_bytes))
    return TestClient(app)


def post(c, body, batch="B1"):
    return c.post(f"/batches/{batch}/document/verify", content=body)


def test_matching_document_verifies():
    r = post(client(), DOC)
    assert r.status_code == 200 and r.json() == {"batch_id": "B1", "match": True, "computed_sha256": SHA, "registered_sha256": SHA}


def test_altered_document_is_detected_and_both_hashes_are_reported():
    altered = DOC.replace(b"99.8", b"89.8")
    r = post(client(), altered)
    assert r.status_code == 200 and r.json()["match"] is False
    assert r.json()["registered_sha256"] == SHA and r.json()["computed_sha256"] == hashlib.sha256(altered).hexdigest() != SHA


def test_uppercase_registered_hash_still_matches():
    assert post(client(doc_hash=SHA.upper()), DOC).json()["match"] is True


def test_batch_without_a_registered_hash_is_a_conflict():
    assert post(client(doc_hash=""), DOC).status_code == 409


def test_unknown_batch_and_malformed_id():
    c = client()
    assert post(c, DOC, batch="NOPE").status_code == 404
    assert post(c, DOC, batch="bad%20id").status_code == 400


def test_empty_and_oversized_bodies():
    c = client(max_bytes=100)
    assert post(c, b"").status_code == 400
    assert post(c, b"x" * 101).status_code == 413                          # declared by Content-Length
    assert post(c, iter([b"x" * 60, b"x" * 60])).status_code == 413        # streamed without a declared length
    assert post(c, b"x" * 100).status_code == 200                          # exactly at the limit is accepted
