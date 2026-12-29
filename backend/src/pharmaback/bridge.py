"""The backend talks to Fabric through a bridge (a Go service using the Fabric Gateway, built later).
This module defines the contract the backend relies on."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Identity:
    org: str
    role: str


class LedgerRejection(Exception):
    """The chaincode rejected the request. code is the ERR_* prefix of the chaincode error text."""

    def __init__(self, code: str, message: str = ""):
        super().__init__(f"{code}: {message}")
        self.code, self.message = code, message


class BridgeUnavailable(Exception):
    """The bridge or ledger could not be reached, or the outcome of a submitted transaction is unknown."""


class BridgeBusy(BridgeUnavailable):
    """The ledger kept reporting read conflicts after the bridge's retries. The request changed nothing; retry later."""


class BridgeError(Exception):
    """The bridge refused the request itself (bad token, unknown identity, malformed request): a configuration or programming error."""


class Bridge(Protocol):
    def verify_identifier(self, batch_id: str) -> dict: ...
    def transfer_custody(self, caller: Identity, request_id: str, transfer: dict) -> dict: ...
