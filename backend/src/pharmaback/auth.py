"""Authentication: users table, scrypt password hashing, HS256 tokens (standard library only) and the login endpoints.
Tokens are re-checked against the users table on every request, so deactivating a user or changing a role takes effect
immediately."""
from __future__ import annotations

import base64
import functools
import hashlib
import hmac
import json
import math
import re
import secrets
import threading
import time
from datetime import datetime, timezone

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import Boolean, Column, String, Table, insert, select, update

from .bridge import Identity
from .db import metadata

users = Table(
    "users", metadata,
    Column("username", String(64), primary_key=True),
    Column("org", String(64), nullable=False),
    Column("role", String(32), nullable=False),
    Column("password_hash", String(256), nullable=False),
    Column("active", Boolean, nullable=False),
    Column("created_ts", String(40), nullable=False),
)

USERNAME_RE = re.compile(r"^[A-Za-z0-9._-]{3,64}$")
MIN_PASSWORD = 12
SCRYPT_N, SCRYPT_R, SCRYPT_P = 2**15, 8, 1


class TokenError(Exception):
    pass


# ---------------------------------------------------------------- passwords
def _maxmem(n: int, r: int) -> int:
    return 128 * n * r * 2 + 2**20


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=SCRYPT_N, r=SCRYPT_R, p=SCRYPT_P,
                        maxmem=_maxmem(SCRYPT_N, SCRYPT_R), dklen=32)
    return f"scrypt${SCRYPT_N}${SCRYPT_R}${SCRYPT_P}${salt.hex()}${dk.hex()}"


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, expect = stored.split("$")
        if scheme != "scrypt":
            return False
        n, r, p = int(n), int(r), int(p)
        want = bytes.fromhex(expect)
        dk = hashlib.scrypt(password.encode("utf-8"), salt=bytes.fromhex(salt), n=n, r=r, p=p,
                            maxmem=_maxmem(n, r) * max(p, 1), dklen=len(want))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk, want)


@functools.lru_cache(maxsize=1)
def _dummy_hash() -> str:
    """Verified against when the user does not exist, so unknown users cost the same time as wrong passwords."""
    return hash_password("not-a-real-password")


# ------------------------------------------------------------------- tokens
def _b64e(b: bytes) -> str:
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode("ascii")


def _b64d(s: str) -> bytes:
    if not re.fullmatch(r"[A-Za-z0-9_-]*", s):
        raise TokenError("bad encoding")
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


_HEADER = _b64e(b'{"alg":"HS256","typ":"JWT"}')


def _sign(msg: str, secret: str) -> bytes:
    return hmac.new(secret.encode("utf-8"), msg.encode("ascii"), hashlib.sha256).digest()


def encode_token(claims: dict, secret: str) -> str:
    payload = _b64e(json.dumps(claims, separators=(",", ":"), sort_keys=True).encode("utf-8"))
    msg = f"{_HEADER}.{payload}"
    return f"{msg}.{_b64e(_sign(msg, secret))}"


def _is_number(x) -> bool:
    return isinstance(x, (int, float)) and not isinstance(x, bool)


def decode_token(token: str, secret: str, now: float) -> dict:
    parts = token.split(".")
    if len(parts) != 3 or parts[0] != _HEADER:  # only HS256 is accepted; "alg" can never be chosen by the client
        raise TokenError("unsupported or malformed token")
    try:
        sig = _b64d(parts[2])
        claims = json.loads(_b64d(parts[1]))
    except ValueError as e:
        raise TokenError("malformed token") from e
    if not hmac.compare_digest(sig, _sign(f"{parts[0]}.{parts[1]}", secret)):
        raise TokenError("bad signature")
    if not isinstance(claims, dict):
        raise TokenError("malformed claims")
    if not _is_number(claims.get("exp")) or now >= claims["exp"]:
        raise TokenError("expired or missing exp")
    if "nbf" in claims and (not _is_number(claims["nbf"]) or now < claims["nbf"]):
        raise TokenError("not yet valid")
    return claims


# -------------------------------------------------------------------- users
def get_user(engine, username):
    with engine.connect() as c:
        return c.execute(select(users).where(users.c.username == username)).first()


def create_user(engine, username: str, org: str, role: str, password: str, roles_by_org: dict) -> None:
    if not USERNAME_RE.match(username):
        raise ValueError("username must be 3-64 characters from A-Z a-z 0-9 . _ -")
    if len(password) < MIN_PASSWORD:
        raise ValueError(f"password must be at least {MIN_PASSWORD} characters")
    if roles_by_org.get(org) != role:
        raise ValueError(f"organization {org} is not registered with role {role}")
    if get_user(engine, username) is not None:
        raise ValueError(f"user {username} already exists")
    with engine.begin() as c:
        c.execute(insert(users).values(username=username, org=org, role=role, password_hash=hash_password(password),
                                       active=True, created_ts=datetime.now(timezone.utc).replace(microsecond=0).isoformat()))


def set_active(engine, username: str, active: bool) -> None:
    with engine.begin() as c:
        if c.execute(update(users).where(users.c.username == username).values(active=active)).rowcount == 0:
            raise ValueError(f"user {username} not found")


def list_users(engine) -> list[dict]:
    with engine.connect() as c:
        rows = c.execute(select(users.c.username, users.c.org, users.c.role, users.c.active).order_by(users.c.username))
        return [dict(r._mapping) for r in rows]


# ----------------------------------------------------------- login handling
class LoginLimiter:
    """Locks a (username, client address) pair after repeated failures. In-memory: per process, reset by a restart."""

    def __init__(self, max_failures: int = 5, window: float = 300.0, clock=time.time):
        self.max_failures, self.window, self.clock = max_failures, window, clock
        self._fails: dict[str, list[float]] = {}
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> list[float]:
        v = [t for t in self._fails.get(key, []) if now - t < self.window]
        if v:
            self._fails[key] = v
        else:
            self._fails.pop(key, None)
        return v

    def blocked(self, key: str) -> int:
        with self._lock:
            now = self.clock()
            v = self._recent(key, now)
            return math.ceil(v[0] + self.window - now) if len(v) >= self.max_failures else 0

    def fail(self, key: str) -> None:
        with self._lock:
            now = self.clock()
            v = self._recent(key, now)
            v.append(now)
            self._fails[key] = v

    def ok(self, key: str) -> None:
        with self._lock:
            self._fails.pop(key, None)


class JwtAuth:
    def __init__(self, engine, secret: str, ttl_seconds: int = 1800, clock=time.time):
        self.engine, self.secret, self.ttl, self.clock = engine, secret, ttl_seconds, clock

    def issue(self, row) -> str:
        now = int(self.clock())
        return encode_token({"sub": row.username, "org": row.org, "role": row.role, "iat": now, "exp": now + self.ttl}, self.secret)

    def __call__(self, request: Request) -> Identity:
        deny = HTTPException(401, "invalid or expired token", headers={"WWW-Authenticate": "Bearer"})
        header = request.headers.get("Authorization", "")
        if not header.startswith("Bearer "):
            raise HTTPException(401, "missing bearer token", headers={"WWW-Authenticate": "Bearer"})
        try:
            claims = decode_token(header[7:], self.secret, self.clock())
        except TokenError:
            raise deny
        row = get_user(self.engine, str(claims.get("sub", "")))
        if row is None or not row.active or row.org != claims.get("org") or row.role != claims.get("role"):
            raise deny
        return Identity(row.org, row.role)


class LoginBody(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=256)


def auth_router(auth: JwtAuth, limiter: LoginLimiter) -> APIRouter:
    router = APIRouter(prefix="/auth")

    @router.post("/login")
    def login(body: LoginBody, request: Request):
        key = f"{body.username.lower()}|{request.client.host if request.client else '?'}"
        wait = limiter.blocked(key)
        if wait:
            raise HTTPException(429, "too many failed attempts, try again later", headers={"Retry-After": str(wait)})
        row = get_user(auth.engine, body.username)
        password_ok = verify_password(body.password, row.password_hash if row else _dummy_hash())
        if row is None or not row.active or not password_ok:
            limiter.fail(key)
            raise HTTPException(401, "invalid credentials")
        limiter.ok(key)
        return {"access_token": auth.issue(row), "token_type": "bearer", "expires_in": auth.ttl}

    @router.get("/me")
    def me(request: Request):
        who = auth(request)
        return {"org": who.org, "role": who.role}

    return router
