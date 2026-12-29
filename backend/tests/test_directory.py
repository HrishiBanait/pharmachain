import hashlib
import json

import pytest
from fastapi.testclient import TestClient

from conftest import BRIDGE_TOKEN
from fakes import StubScorer
from pharmaback.cli import main as cli
from pharmaback.directory import DbDirectory
from pharmaback.main import DEFAULT_ROLES, create, make_engine


def test_seed_only_when_empty_and_lookup(tmp_path):
    e = make_engine(f"sqlite:///{tmp_path}/d.db")
    d = DbDirectory(e, seed=DEFAULT_ROLES)
    assert d.role_of("AuditorMSP") == "auditor" and d.role_of("GhostMSP") is None and len(d.all()) == 5
    d.set_role("AuditorMSP", "pharmacy")
    assert DbDirectory(e, seed=DEFAULT_ROLES).role_of("AuditorMSP") == "pharmacy"   # a second start does not re-seed


def test_set_role_validation_and_upsert(tmp_path):
    d = DbDirectory(make_engine(f"sqlite:///{tmp_path}/d.db"))
    d.set_role("NewOrgMSP", "distributor")
    d.set_role("NewOrgMSP", "pharmacy")
    assert d.all() == {"NewOrgMSP": "pharmacy"}
    for org, role in (("bad org!", "pharmacy"), ("X", "king"), ("", "pharmacy")):
        with pytest.raises(ValueError):
            d.set_role(org, role)


def test_changes_persist_across_restarts(tmp_path):
    url = f"sqlite:///{tmp_path}/d.db"
    DbDirectory(make_engine(url)).set_role("PersistMSP", "wholesaler")
    assert DbDirectory(make_engine(url)).role_of("PersistMSP") == "wholesaler"


def test_cli_org_and_hash_commands(tmp_path, capsys):
    e = {"DATABASE_URL": f"sqlite:///{tmp_path}/c.db"}
    assert cli(["list-orgs"], env=e) == 0
    assert "AuditorMSP\tauditor" in capsys.readouterr().out
    assert cli(["set-org", "--org", "NewMSP", "--role", "pharmacy"], env=e) == 0
    cli(["list-orgs"], env=e)
    assert "NewMSP\tpharmacy" in capsys.readouterr().out
    assert cli(["set-org", "--org", "NewMSP", "--role", "king"], env=e) == 1
    f = tmp_path / "doc.txt"
    f.write_bytes(b"hello")
    capsys.readouterr()
    assert cli(["hash-file", str(f)], env=e) == 0
    assert capsys.readouterr().out.strip() == hashlib.sha256(b"hello").hexdigest()
    assert cli(["hash-file", str(tmp_path / "missing")], env=e) == 1


def test_backend_scores_with_the_database_directory(url, tmp_path):
    e = {"BRIDGE_URL": url, "BRIDGE_TOKEN": BRIDGE_TOKEN, "DATABASE_URL": f"sqlite:///{tmp_path}/m.db", "PHARMACHAIN_DEV_AUTH": "1"}
    s = StubScorer()
    client = TestClient(create(e, scorer=s))
    hdr = {"X-Org": "ManufacturerMSP", "X-Role": "manufacturer"}
    body = {"request_id": "dir-1", "transfer_id": "TD1", "batch_id": "B-OK", "to_org": "WholesalerMSP", "qty": 7}
    assert client.post("/transfers", json=body, headers=hdr).status_code == 200
    assert s.seen[-1]["to_role_code"] == 1                                   # wholesaler, from the seeded directory
    assert cli(["set-org", "--org", "WholesalerMSP", "--role", "distributor"], env=e) == 0
    assert client.post("/transfers", json={**body, "request_id": "dir-2", "transfer_id": "TD2"}, headers=hdr).status_code == 200
    assert s.seen[-1]["to_role_code"] == 2                                   # takes effect without a restart
