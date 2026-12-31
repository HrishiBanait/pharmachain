import os
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCRIPT = ROOT / "deploy" / "scripts" / "check-hygiene.sh"
PRIVATE_MARKER = "-----BEGIN " + "EC PRIVATE KEY-----"      # built in pieces so this file itself is not flagged

pytestmark = pytest.mark.skipif(subprocess.run(["which", "git"], capture_output=True).returncode != 0, reason="needs git")


def repo(tmp_path, files):
    tmp_path.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q"], cwd=tmp_path, check=True)
    for name, content in files.items():
        p = tmp_path / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content if isinstance(content, bytes) else content.encode())
    subprocess.run(["git", "add", "-A"], cwd=tmp_path, check=True)
    return tmp_path


def check(path, **env):
    return subprocess.run(["bash", str(SCRIPT)], cwd=path, capture_output=True, text=True, env={**os.environ, **env})


def test_a_clean_repository_passes(tmp_path):
    r = check(repo(tmp_path, {"README.md": "hello", "src/app.py": "print(1)"}))
    assert r.returncode == 0 and "HYGIENE OK" in r.stdout


def test_a_tracked_private_key_fails_and_is_named(tmp_path):
    r = check(repo(tmp_path, {"keys/server.key": f"{PRIVATE_MARKER}\nabc\n"}))
    assert r.returncode == 1 and "private key material in keys/server.key" in r.stdout and "HYGIENE OK" not in r.stdout


def test_tracked_network_crypto_material_fails(tmp_path):
    r = check(repo(tmp_path, {"fabric/network/organizations/peerOrganizations/x/msp/config.yaml": "x"}))
    assert r.returncode == 1 and "organizations/" in r.stdout


def test_a_tracked_env_file_fails_but_an_example_file_does_not(tmp_path):
    assert check(repo(tmp_path / "a", {".env": "SECRET=1"})).returncode == 1
    (tmp_path / "b").mkdir()
    assert check(repo(tmp_path / "b", {"env.example": "SECRET=changeme"})).returncode == 0


def test_oversized_files_fail_at_the_configured_limit(tmp_path):
    r = check(repo(tmp_path, {"data.bin": b"\0" * (2 * 1024 * 1024)}), MAX_FILE_MB="1")
    assert r.returncode == 1 and "data.bin" in r.stdout
    assert check(tmp_path, MAX_FILE_MB="3").returncode == 0


def test_every_shell_script_in_the_repository_parses():
    scripts = sorted(list((ROOT / "deploy" / "scripts").glob("*.sh")) + list((ROOT / "fabric" / "network" / "scripts").glob("*.sh"))
                     + [ROOT / "backend" / "run-dev.sh", ROOT / "bridge" / "pin-deps.sh", ROOT / "fabric" / "chaincode" / "pharmachain" / "pin-deps.sh"])
    assert len(scripts) >= 20
    bad = [str(s.relative_to(ROOT)) for s in scripts if subprocess.run(["bash", "-n", str(s)], capture_output=True).returncode != 0]
    assert bad == []
