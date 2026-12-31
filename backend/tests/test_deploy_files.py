import os
import re
import subprocess
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")
ROOT = Path(__file__).resolve().parents[2]
DEPLOY = ROOT / "deploy"
COMPOSE = DEPLOY / "docker-compose.app.yml"


def load(p):
    return yaml.safe_load(Path(p).read_text())


def env_of(svc):
    e = svc.get("environment", {})
    return e if isinstance(e, dict) else dict(x.split("=", 1) for x in e)


def test_services_and_published_ports():
    c = load(COMPOSE)
    assert set(c["services"]) == {"postgres", "migrate", "bridge", "backend", "frontend"}
    assert {n for n, s in c["services"].items() if s.get("ports")} == {"frontend"}
    (mapping,) = c["services"]["frontend"]["ports"]
    assert mapping.startswith("${PUBLIC_BIND:-127.0.0.1}:")


def test_secrets_are_required_and_development_authentication_is_never_enabled():
    c, text = load(COMPOSE), COMPOSE.read_text()
    assert "DEV_AUTH" not in text
    be = env_of(c["services"]["backend"])
    for k in ("DATABASE_URL", "BRIDGE_TOKEN", "PHARMACHAIN_JWT_SECRET", "PHARMACHAIN_SERIAL_PEPPER", "PHARMACHAIN_PUBLIC_URL"):
        assert ":?" in be[k], k
    assert ":?" in env_of(c["services"]["postgres"])["POSTGRES_PASSWORD"] and ":?" in env_of(c["services"]["bridge"])["BRIDGE_TOKEN"]
    assert be["MODEL_DIR"] == "/models" and any(v.endswith(":/models:ro") for v in c["services"]["backend"]["volumes"])


def test_only_the_bridge_touches_the_fabric_network_and_it_mounts_no_ca_keys():
    c = load(COMPOSE)
    s = c["services"]
    assert set(s["bridge"]["networks"]) == {"app", "fabric"}
    for name in ("backend", "frontend", "postgres", "migrate"):
        assert "fabric" not in s[name]["networks"], name
    assert c["networks"]["fabric"] == {"name": "pharmachain_net", "external": True}
    assert s["bridge"]["user"].startswith("${BRIDGE_UID")
    vols = s["bridge"]["volumes"]
    assert len(vols) == 1 and vols[0].endswith(":ro") and "peerOrganizations" in vols[0] and "fabric-ca" not in vols[0]
    assert env_of(s["bridge"])["FABRIC_PEER_HOST_TEMPLATE"] == "peer0.{org}.{domain}"


def test_start_order_and_health_checks():
    s = load(COMPOSE)["services"]
    assert s["backend"]["depends_on"]["migrate"]["condition"] == "service_completed_successfully"
    assert s["backend"]["depends_on"]["postgres"]["condition"] == "service_healthy"
    assert s["frontend"]["depends_on"]["backend"]["condition"] == "service_healthy"
    assert s["migrate"]["command"] == ["alembic", "upgrade", "head"] and s["migrate"]["restart"] == "no"
    assert all("healthcheck" in s[n] for n in ("postgres", "backend", "frontend"))
    assert s["backend"]["image"] == s["migrate"]["image"]


def test_dockerfiles_are_hardened():
    d = DEPLOY / "docker"
    be, br, fe = (d / "backend.Dockerfile").read_text(), (d / "bridge.Dockerfile").read_text(), (d / "frontend.Dockerfile").read_text()
    assert re.search(r"^USER app$", be, re.M) and "HEALTHCHECK" in be and "libgomp1" in be and "--proxy-headers" in be
    assert "distroless/static" in br and "nonroot" in br and "CGO_ENABLED=0" in br and "go mod download" in br
    assert "nginx-unprivileged" in fe and "npm ci" in fe


def test_every_copied_source_exists_in_the_repository():
    for name in ("backend", "bridge", "frontend"):
        df = (DEPLOY / "docker" / f"{name}.Dockerfile").read_text()
        args = dict(re.findall(r"^ARG (\w+)=(\S+)", df, re.M))
        found = 0
        for ln in df.splitlines():
            m = re.match(r"COPY (?!--from)(.+)", ln)
            if not m:
                continue
            for src in m.group(1).split()[:-1]:
                src = re.sub(r"\$\{(\w+)\}", lambda k: args[k.group(1)], src)
                assert (ROOT / src).exists(), f"{name}.Dockerfile copies {src}, which does not exist (is go.sum / package-lock.json committed?)"
                found += 1
        assert found >= 3


def test_dockerignore_keeps_secrets_and_bulk_out_of_images():
    lines = set((ROOT / ".dockerignore").read_text().split())
    assert {".git", "fabric/network/organizations", "deploy/.env", "deploy/certs", "**/node_modules", "docs/evidence", "benchmarks/results"} <= lines


@pytest.mark.parametrize("name", ["nginx.conf", "nginx-tls.conf"])
def test_nginx_is_locked_down(name):
    t = (DEPLOY / "docker" / name).read_text()
    assert "server_tokens off;" in t
    csp = re.search(r'add_header Content-Security-Policy "([^"]+)"', t).group(1)
    for d in ("default-src 'self'", "script-src 'self'", "style-src 'self'", "object-src 'none'", "frame-ancestors 'none'", "base-uri 'none'", "img-src 'self' data:"):
        assert d in csp, d
    assert "unsafe-inline" not in csp and "unsafe-eval" not in csp
    for h in ("X-Content-Type-Options", "Referrer-Policy", "Permissions-Policy", "X-Frame-Options"):
        assert h in t
    for block in re.findall(r"location [^{]*\{([^}]*)\}", t):
        assert "add_header" not in block, "an add_header inside a location drops the server-level security headers"
    assert "proxy_set_header X-Forwarded-For $remote_addr;" in t and "proxy_pass http://backend:8000/;" in t
    assert "location = /api/auth/login" in t and "limit_req zone=login" in t and "try_files $uri /index.html;" in t
    if name == "nginx-tls.conf":
        assert "Strict-Transport-Security" in t and "ssl_protocols TLSv1.2 TLSv1.3;" in t and "return 301 https://" in t


def test_env_example_covers_every_required_variable_with_placeholders_only():
    required = set(re.findall(r"\$\{([A-Z_]+):\?", COMPOSE.read_text()))
    values = dict(ln.split("=", 1) for ln in (DEPLOY / "env.example").read_text().splitlines() if "=" in ln and not ln.startswith("#"))
    assert required <= set(values) and {"PG_PASSWORD", "BRIDGE_TOKEN", "PHARMACHAIN_JWT_SECRET", "PHARMACHAIN_SERIAL_PEPPER"} <= required
    for k in ("PG_PASSWORD", "BRIDGE_TOKEN", "PHARMACHAIN_JWT_SECRET", "PHARMACHAIN_SERIAL_PEPPER"):
        assert values[k] == "CHANGE_ME"


def test_make_env_writes_random_private_secrets_and_never_overwrites_silently(tmp_path):
    script, env = DEPLOY / "scripts" / "make-env.sh", {**os.environ, "DEPLOY_DIR": str(tmp_path)}
    run = lambda *a, **e: subprocess.run(["bash", str(script), *a], env={**env, **e}, capture_output=True, text=True)
    r = run("https://pharma.test")
    assert r.returncode == 0
    out = tmp_path / ".env"
    vals = dict(ln.split("=", 1) for ln in out.read_text().splitlines())
    assert oct(out.stat().st_mode & 0o777) == "0o600"
    assert re.fullmatch(r"[0-9a-f]{48}", vals["PG_PASSWORD"]) and re.fullmatch(r"[0-9a-f]{48}", vals["BRIDGE_TOKEN"])
    assert re.fullmatch(r"[0-9a-f]{64}", vals["PHARMACHAIN_JWT_SECRET"]) and re.fullmatch(r"[0-9a-f]{64}", vals["PHARMACHAIN_SERIAL_PEPPER"])
    assert vals["PHARMACHAIN_PUBLIC_URL"] == "https://pharma.test" and vals["BRIDGE_UID"] == str(os.getuid()) and vals["PUBLIC_BIND"] == "127.0.0.1"
    assert set(re.findall(r"\$\{([A-Z_]+):\?", COMPOSE.read_text())) <= set(vals)
    before = out.read_text()
    again = run()
    assert again.returncode == 1 and "already exists" in again.stdout and out.read_text() == before
    assert run(FORCE="1").returncode == 0 and out.read_text() != before


def test_tls_override_adds_certificates_and_the_tls_configuration():
    o = load(DEPLOY / "docker-compose.tls.yml")["services"]["frontend"]
    assert o["build"]["args"]["NGINX_CONF"] == "nginx-tls.conf"
    assert any(v.endswith(":/certs:ro") for v in o["volumes"]) and any("8443" in p for p in o["ports"])


def test_ci_builds_the_three_images():
    steps = load(ROOT / ".github" / "workflows" / "ci.yml")["jobs"]["images"]["steps"]
    cmds = " ".join(s.get("run", "") for s in steps)
    for n in ("backend", "bridge", "frontend"):
        assert f"deploy/docker/{n}.Dockerfile" in cmds and (DEPLOY / "docker" / f"{n}.Dockerfile").exists()
