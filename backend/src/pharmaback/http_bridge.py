"""Client for the Go Fabric bridge (see bridge/). Implements the Bridge protocol over HTTP.

The signing identity is chosen by role: the bridge keeps one wallet entry per organization key (manufacturer,
wholesaler, ...), which equals the caller's role in this design."""
from __future__ import annotations

import httpx2 as httpx

from .bridge import BridgeBusy, BridgeError, BridgeUnavailable, Identity, LedgerRejection


class HttpBridge:
    def __init__(self, base_url: str, token: str, read_org: str = "auditor", timeout: float = 100.0, client: httpx.Client | None = None):
        if not token:
            raise ValueError("a bridge token is required")
        self._client = client or httpx.Client(base_url=base_url.rstrip("/"), timeout=timeout)
        self._token, self._read_org = token, read_org

    def _headers(self, org: str) -> dict:
        return {"Authorization": f"Bearer {self._token}", "X-Fabric-Org": org, "X-Fabric-User": "appuser"}

    def _call(self, method: str, path: str, org: str, json=None) -> dict:
        try:
            r = self._client.request(method, path, headers=self._headers(org), json=json)
        except httpx.HTTPError as e:  # connection refused, timeout, ...
            raise BridgeUnavailable(f"bridge unreachable: {type(e).__name__}") from e
        try:
            body = r.json()
        except ValueError:
            body = {}
        if r.status_code == 200:
            return body["result"]
        code, message = body.get("code", ""), body.get("message", "")
        if r.status_code in (404, 409) and code.startswith("ERR_"):
            raise LedgerRejection(code, message)
        if r.status_code == 503 and code == "ERR_MVCC_CONFLICT":
            raise BridgeBusy(message or "ledger busy")
        if r.status_code in (400, 401):
            raise BridgeError(f"bridge refused the request ({r.status_code} {code}): {message}")
        raise BridgeUnavailable(f"bridge error {r.status_code} {code}: {message}")

    def verify_identifier(self, batch_id: str) -> dict:
        return self._call("GET", f"/v1/batches/{batch_id}", self._read_org)

    def transfer_custody(self, caller: Identity, request_id: str, transfer: dict) -> dict:
        return self._call("POST", "/v1/transfers", caller.role, json={"requestId": request_id, **transfer})

    def flag_duplicate_scan(self, batch_id: str, serial_hash: str, scan_count: int, first_scan_ts: str) -> dict:
        """Records a repeat scan on the ledger as the auditor service identity. The request id is derived from the serial and
        count, so a retry is idempotent (the ledger answers ERR_DUPLICATE_REQUEST or ERR_STALE_SCAN, both meaning 'already recorded')."""
        args = [f"dup-{serial_hash[:20]}-{scan_count}", batch_id, serial_hash, str(scan_count), first_scan_ts]
        return self._call("POST", "/v1/tx/FlagDuplicateScan", self._read_org, json={"args": args})

    def submit_tx(self, caller, function: str, args: list) -> dict:
        """Submits any allow-listed state-changing chaincode function as the caller's organization."""
        return self._call("POST", f"/v1/tx/{function}", caller.role, json={"args": [str(a) for a in args]})

    def list_holdings(self, caller) -> list:
        return self._call("GET", "/v1/holdings", caller.role)

    def list_incoming(self, caller) -> list:
        return self._call("GET", "/v1/incoming", caller.role)

    def get_history(self, caller, batch_id: str) -> dict:
        return self._call("GET", f"/v1/batches/{batch_id}/history", caller.role)

    def submit_tx(self, caller, function: str, args: list) -> dict:
        """Submits any allow-listed state-changing chaincode function as the caller's organization."""
        return self._call("POST", f"/v1/tx/{function}", caller.role, json={"args": [str(a) for a in args]})

    def list_holdings(self, caller) -> list:
        return self._call("GET", "/v1/holdings", caller.role)

    def list_incoming(self, caller) -> list:
        return self._call("GET", "/v1/incoming", caller.role)

    def get_history(self, caller, batch_id: str) -> dict:
        return self._call("GET", f"/v1/batches/{batch_id}/history", caller.role)
