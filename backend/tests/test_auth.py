import json

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select, update

from fakes import StubScorer
from pharmaback import auth
from pharmaback.auth import (LoginLimiter, TokenError, create_user, decode_token, encode_token, hash_password, list_users,
                             set_active, users, verify_password)
from pharmaback.cli import main as cli_main
from pharmaback.db import metadata
from pharmaback.main import DEFAULT_ROLES, create, make_engine

SECRET = "s" * 32
PW = "correct horse battery"
NOW = 1_800_000_000


@pytest.fixture(autouse=True)
def fast_scrypt(monkeypatch):
    monkeypatch.setattr(auth, "SCRYPT_N", 2**4)
    auth._dummy_hash.cache_clear()


def env(tmp_path, **extra):
    return {"BRIDGE_TOKEN": "t", "DATABASE_URL": f"sqlite:///{tmp_path}/a.db", "PHARMACHAIN_JWT_SECRET": SECRET, **extra}


def setup(tmp_path, **extra):
    e = env(tmp_path, **extra)
    client = TestClient(create(e, scorer=StubScorer()))
    return client, make_engine(e["DATABASE_URL"])


def login(client, user, pw=PW):
    return client.post("/auth/login", json={"username": user, "password": pw})


def bearer(token):
    return {"Authorization": f"Bearer {token}"}


def add(engine, name, org="AuditorMSP", role="auditor"):
    create_user(engine, name, org, role, PW, DEFAULT_ROLES)


def test_password_hash_roundtrip_and_format():
    h = hash_password(PW)
    assert h.startswith("scrypt$16$8$1$") and h.count("$") == 5
    assert verify_password(PW, h) and not verify_password(PW + "x", h)
    assert hash_password(PW) != h  # random salt


def test_password_verification_rejects_wrong_and_malformed():
    h = hash_password(PW)
    for bad in ("", "nonsense", "bcrypt$1$2$3$aa$bb", "scrypt$16$8$1$zz$zz", h.rsplit("$", 1)[0], h + "$extra"):
        assert verify_password(PW, bad) is False


def test_token_roundtrip():
    t = encode_token({"sub": "a", "exp": NOW + 60}, SECRET)
    assert t.count(".") == 2 and decode_token(t, SECRET, NOW)["sub"] == "a"


def test_token_rejections():
    good = encode_token({"sub": "a", "exp": NOW + 60}, SECRET)
    h, p, s = good.split(".")
    forged = auth._b64e(json.dumps({"sub": "admin", "exp": NOW + 60}).encode())
    none_h = auth._b64e(b'{"alg":"none","typ":"JWT"}')
    hs512 = auth._b64e(b'{"alg":"HS512","typ":"JWT"}')
    cases = {
        "tampered payload": f"{h}.{forged}.{s}",
        "wrong secret": encode_token({"sub": "a", "exp": NOW + 60}, "x" * 32),
        "expired": encode_token({"sub": "a", "exp": NOW - 1}, SECRET),
        "exp exactly now": encode_token({"sub": "a", "exp": NOW}, SECRET),
        "missing exp": encode_token({"sub": "a"}, SECRET),
        "string exp": encode_token({"sub": "a", "exp": "9999999999"}, SECRET),
        "not yet valid": encode_token({"sub": "a", "exp": NOW + 60, "nbf": NOW + 30}, SECRET),
        "alg none": f"{none_h}.{p}.",
        "alg none with signature": f"{none_h}.{p}.{s}",
        "other algorithm": f"{hs512}.{p}.{s}",
        "two parts": f"{h}.{p}",
        "four parts": good + ".x",
        "empty": "",
        "garbage": "not a token",
        "bad base64": f"{h}.***.{s}",
    }
    for name, tok in cases.items():
        with pytest.raises(TokenError):
            decode_token(tok, SECRET, NOW)


def test_create_user_validation(tmp_path):
    engine = make_engine(f"sqlite:///{tmp_path}/u.db")
    metadata.create_all(engine)
    ok = dict(org="AuditorMSP", role="auditor", password=PW, roles_by_org=DEFAULT_ROLES)
    create_user(engine, "alice", **ok)
    for kw in ({"username": "x"}, {"username": "bad name"}, {"password": "short"}, {"role": "manufacturer"},
               {"org": "GhostMSP"}, {"username": "alice"}):
        args = {"username": "bob", **ok, **kw}
        with pytest.raises(ValueError):
            create_user(engine, args.pop("username"), **args)
    assert [u["username"] for u in list_users(engine)] == ["alice"]


def test_login_me_and_role_enforcement(tmp_path):
    client, engine = setup(tmp_path)
    add(engine, "alice")
    add(engine, "mike", "ManufacturerMSP", "manufacturer")
    r = login(client, "alice")
    assert r.status_code == 200 and r.json()["token_type"] == "bearer" and r.json()["expires_in"] == 1800
    tok = r.json()["access_token"]
    assert client.get("/auth/me", headers=bearer(tok)).json() == {"org": "AuditorMSP", "role": "auditor"}
    assert client.get("/audit/rejected", headers=bearer(tok)).status_code == 200
    mtok = login(client, "mike").json()["access_token"]
    assert client.get("/audit/rejected", headers=bearer(mtok)).status_code == 403
    assert client.get("/audit/rejected").status_code == 401
    assert client.get("/audit/rejected", headers=bearer("garbage")).status_code == 401
    assert client.get("/health").status_code == 200
    with engine.connect() as c:
        stored = c.execute(select(users.c.password_hash)).scalars().all()
    assert stored and all(PW not in s and s.startswith("scrypt$") for s in stored)


def test_login_failures_are_uniform_and_never_issue_tokens(tmp_path):
    client, engine = setup(tmp_path)
    add(engine, "alice")
    wrong, unknown = login(client, "alice", "wrong password!!"), login(client, "nobody")
    assert wrong.status_code == unknown.status_code == 401
    assert wrong.json() == unknown.json() == {"detail": "invalid credentials"}
    assert "access_token" not in wrong.text and "access_token" not in unknown.text
    assert client.post("/auth/login", json={"username": "alice"}).status_code == 422


def test_deactivated_user_is_locked_out_immediately(tmp_path):
    client, engine = setup(tmp_path)
    add(engine, "alice")
    tok = login(client, "alice").json()["access_token"]
    assert client.get("/auth/me", headers=bearer(tok)).status_code == 200
    set_active(engine, "alice", False)
    assert client.get("/auth/me", headers=bearer(tok)).status_code == 401
    assert login(client, "alice").status_code == 401


def test_stale_role_in_token_is_rejected(tmp_path):
    client, engine = setup(tmp_path)
    add(engine, "alice", "ManufacturerMSP", "manufacturer")
    tok = login(client, "alice").json()["access_token"]
    with engine.begin() as c:
        c.execute(update(users).where(users.c.username == "alice").values(role="auditor"))
    assert client.get("/auth/me", headers=bearer(tok)).status_code == 401


def test_lockout_after_repeated_failures(tmp_path):
    client, engine = setup(tmp_path)
    add(engine, "alice")
    add(engine, "mike", "ManufacturerMSP", "manufacturer")
    for _ in range(5):
        assert login(client, "alice", "wrong password!!").status_code == 401
    r = login(client, "alice")  # correct password, but locked
    assert r.status_code == 429 and int(r.headers["retry-after"]) > 0
    assert login(client, "mike").status_code == 200  # other users are unaffected


def test_mode_selection_and_secret_strength(tmp_path):
    with pytest.raises(RuntimeError, match="at least 32"):
        create(env(tmp_path, PHARMACHAIN_JWT_SECRET="short"), scorer=StubScorer())
    with pytest.raises(RuntimeError, match="not both"):
        create(env(tmp_path, PHARMACHAIN_DEV_AUTH="1"), scorer=StubScorer())
    e = env(tmp_path)
    del e["PHARMACHAIN_JWT_SECRET"]
    client = TestClient(create(e, scorer=StubScorer()))
    assert client.post("/auth/login", json={"username": "a", "password": "b"}).status_code == 404
    assert client.get("/audit/rejected", headers={"X-Org": "AuditorMSP", "X-Role": "auditor"}).status_code == 503


def test_cli_create_list_deactivate(tmp_path, capsys):
    e = {"DATABASE_URL": f"sqlite:///{tmp_path}/c.db", "NEWPW": PW}
    assert cli_main(["create-user", "--username", "alice", "--org", "AuditorMSP", "--role", "auditor", "--password-env", "NEWPW"], env=e) == 0
    assert cli_main(["list-users"], env=e) == 0
    out = capsys.readouterr().out
    assert "created alice" in out and "alice\tAuditorMSP\tauditor\tactive" in out
    assert cli_main(["deactivate-user", "--username", "alice"], env=e) == 0
    cli_main(["list-users"], env=e)
    assert "alice\tAuditorMSP\tauditor\tinactive" in capsys.readouterr().out
    assert cli_main(["activate-user", "--username", "alice"], env=e) == 0


def test_cli_errors_are_reported_not_raised(tmp_path, capsys):
    e = {"DATABASE_URL": f"sqlite:///{tmp_path}/c.db", "NEWPW": PW}
    base = ["create-user", "--username", "alice", "--org", "AuditorMSP", "--role", "auditor", "--password-env", "NEWPW"]
    assert cli_main(base, env=e) == 0
    capsys.readouterr()
    assert cli_main(base, env=e) == 1 and "already exists" in capsys.readouterr().err
    assert cli_main(["create-user", "--username", "bob", "--org", "AuditorMSP", "--role", "manufacturer", "--password-env", "NEWPW"], env=e) == 1
    assert cli_main(["create-user", "--username", "carol", "--org", "AuditorMSP", "--role", "auditor", "--password-env", "MISSING"], env=e) == 1
    assert cli_main(["deactivate-user", "--username", "ghost"], env=e) == 1


def test_limiter_window_expiry_and_reset():
    t = [1000.0]
    lim = LoginLimiter(max_failures=3, window=60, clock=lambda: t[0])
    for _ in range(3):
        lim.fail("k")
    assert lim.blocked("k") == 60
    t[0] += 61
    assert lim.blocked("k") == 0
    for _ in range(3):
        lim.fail("k")
    lim.ok("k")
    assert lim.blocked("k") == 0 and lim.blocked("other") == 0
