"""Administration (auditor only): users, the organization directory and the on-chain participant registry."""
from __future__ import annotations

from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Path, Request
from pydantic import BaseModel, Field

from .auth import create_user, list_users, set_active
from .bridge import Identity, LedgerRejection
from .operations import ledger_status

ROLE = Literal["manufacturer", "wholesaler", "distributor", "pharmacy", "auditor"]
ORG = r"^[A-Za-z0-9._-]{1,64}$"


class NewUser(BaseModel):
    username: str = Field(min_length=3, max_length=64)
    org: str = Field(pattern=ORG)
    role: ROLE
    password: str = Field(min_length=1, max_length=256)


class ActiveBody(BaseModel):
    active: bool


class ParticipantBody(BaseModel):
    request_id: str = Field(pattern=r"^[A-Za-z0-9._-]{1,128}$")
    org: str = Field(pattern=ORG)
    role: ROLE
    status: Literal["ACTIVE", "SUSPENDED", "REVOKED"]


def admin_router(engine, directory, bridge, auth) -> APIRouter:
    router = APIRouter()

    def auditor(request: Request) -> Identity:
        me = auth(request)
        if me.role != "auditor":
            raise HTTPException(403, "auditor role required")
        return me

    @router.get("/admin/users")
    def users(_: Identity = Depends(auditor)):
        return list_users(engine)

    @router.get("/admin/orgs")
    def orgs(_: Identity = Depends(auditor)):
        return [{"org": o, "role": r} for o, r in sorted(directory.all().items())]

    @router.post("/admin/users", status_code=201)
    def add_user(b: NewUser, _: Identity = Depends(auditor)):
        try:
            create_user(engine, b.username, b.org, b.role, b.password, directory.all())
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"username": b.username, "org": b.org, "role": b.role, "active": True}

    @router.post("/admin/users/{username}/active")
    def set_user_active(username: Annotated[str, Path(pattern=r"^[A-Za-z0-9._-]{3,64}$")], b: ActiveBody, _: Identity = Depends(auditor)):
        rows = list_users(engine)
        target = next((u for u in rows if u["username"] == username), None)
        if target is None:
            raise HTTPException(404, "user not found")
        if not b.active and target["role"] == "auditor" and target["active"]:
            if sum(1 for u in rows if u["role"] == "auditor" and u["active"]) <= 1:
                raise HTTPException(409, "cannot deactivate the last active auditor")
        set_active(engine, username, b.active)
        return {"username": username, "active": b.active}

    @router.post("/admin/participants")
    def participant(b: ParticipantBody, me: Identity = Depends(auditor)):
        try:
            result = bridge.submit_tx(me, "SetParticipantStatus", [b.request_id, b.org, b.role, b.status])
        except LedgerRejection as e:
            raise HTTPException(ledger_status(e.code), {"code": e.code, "message": e.message})
        if b.status == "ACTIVE" and hasattr(directory, "set_role"):
            directory.set_role(b.org, b.role)
        return result

    return router
