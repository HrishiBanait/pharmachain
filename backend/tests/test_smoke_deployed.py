import http.server
import os
import shutil
import subprocess
import threading
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "deploy" / "scripts" / "smoke-deployed.sh"
pytestmark = pytest.mark.skipif(shutil.which("curl") is None, reason="needs curl")


def serve(csp=True, health=True):
    class H(http.server.BaseHTTPRequestHandler):
        server_version, sys_version = "nginx", ""

        def log_message(self, *a):
            pass

        def send(self, code, body, ctype="text/html"):
            b = body.encode()
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(b)))
            if csp:
                self.send_header("Content-Security-Policy", "default-src 'self'; script-src 'self'")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(b)

        def do_GET(self):
            if self.path == "/api/health":
                self.send(200 if health else 502, '{"status":"ok"}', "application/json")
            elif self.path == "/api/audit/rejected":
                self.send(401, '{"detail":"missing bearer token"}', "application/json")
            elif self.path.startswith("/api/v/"):
                self.send(404, '{"detail":{"registered":false}}', "application/json")
            else:
                self.send(200, '<html><div id="root"></div></html>')

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length", 0)))
            self.send(401, '{"detail":"invalid credentials"}', "application/json")

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def smoke(port):
    return subprocess.run(["bash", str(SCRIPT)], env={**os.environ, "BASE_URL": f"http://127.0.0.1:{port}"}, capture_output=True, text=True, timeout=120)


def test_a_correct_deployment_passes_all_nine_checks():
    srv = serve()
    try:
        r = smoke(srv.server_address[1])
    finally:
        srv.shutdown()
    assert r.returncode == 0 and r.stdout.count("PASS:") == 9 and "FAIL" not in r.stdout and "SMOKE TEST PASSED" in r.stdout, r.stdout


def test_a_missing_security_header_or_unhealthy_backend_fails_only_that_check():
    srv = serve(csp=False, health=False)
    try:
        r = smoke(srv.server_address[1])
    finally:
        srv.shutdown()
    assert r.returncode == 1 and "FAIL: content security policy is set" in r.stdout and "FAIL: backend is healthy through the proxy" in r.stdout
    assert r.stdout.count("FAIL:") == 2 and "SMOKE TEST FAILED" in r.stdout


def test_an_unreachable_server_fails_everything():
    srv = serve()
    port = srv.server_address[1]
    srv.shutdown()
    srv.server_close()
    r = smoke(port)
    assert r.returncode == 1 and r.stdout.count("PASS:") == 1
    assert "PASS: the server does not reveal its version" in r.stdout
    assert r.stdout.count("FAIL:") >= 7
