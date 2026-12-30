"""Composition root: builds the whole backend from environment variables.

    PYTHONPATH=src:../ml/src uvicorn --factory pharmaback.main:create --port 8000

Environment:
    BRIDGE_URL, BRIDGE_TOKEN        Fabric bridge (token required)
    MODEL_DIR                       directory with best_model.joblib and model_card.json (default ../ml/reports/models)
    DATABASE_URL                    SQLAlchemy URL (default sqlite:///pharmachain.db; PostgreSQL has not been exercised yet)
    PHARMACHAIN_ORG_ROLES           JSON {"ManufacturerMSP": "manufacturer", ...} (default: the five organizations)
    PHARMACHAIN_JWT_SECRET          >= 32 characters; enables login (POST /auth/login) with users from pharmaback.cli
    PHARMACHAIN_TOKEN_TTL           token lifetime in seconds (default 1800)
    PHARMACHAIN_DEV_AUTH=1          trust X-Org / X-Role headers. DEVELOPMENT ONLY. Cannot be combined with the JWT secret.
With neither of the last two set, every authenticated route is refused.
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime

from sqlalchemy import create_engine, select
from sqlalchemy.pool import StaticPool

from .app import DevHeaderAuth, create_app, deny_all
from .audit import AuditLog
from .directory import DbDirectory
from .documents import document_router
from .auth import JwtAuth, LoginLimiter, auth_router
from .db import metadata, transfer_log
from .features import OnlineFeatureState
from .http_bridge import HttpBridge
from .admin import admin_router
from .operations import operations_router
from .serials import SerialService, serial_router
from .service import Deps

log = logging.getLogger("pharmachain")
DEFAULT_ROLES = {"ManufacturerMSP": "manufacturer", "WholesalerMSP": "wholesaler", "DistributorMSP": "distributor",
                 "PharmacyMSP": "pharmacy", "AuditorMSP": "auditor"}


class StaticDirectory:
    def __init__(self, roles: dict[str, str]):
        self.roles = dict(roles)

    def role_of(self, org: str):
        return self.roles.get(org)

    def all(self) -> dict:
        return dict(self.roles)


def make_engine(url: str):
    if url.startswith("sqlite"):
        kwargs = {"connect_args": {"check_same_thread": False}}
        if ":memory:" in url or url == "sqlite://":
            kwargs["poolclass"] = StaticPool
        return create_engine(url, **kwargs)
    return create_engine(url, pool_pre_ping=True)


def restore_feature_state(engine) -> OnlineFeatureState:
    """Rebuild the live feature history from committed transfers (after a restart)."""
    with engine.connect() as c:
        rows = [dict(r._mapping) for r in c.execute(select(transfer_log))]
    for r in rows:
        r["ts"] = datetime.fromisoformat(r["ts"].rstrip("Z"))
    return OnlineFeatureState.from_history(rows)


def resolve_roles(env, engine) -> dict:
    """Organization -> role: the explicit PHARMACHAIN_ORG_ROLES JSON if given, otherwise the database directory (seeded once)."""
    if env.get("PHARMACHAIN_ORG_ROLES"):
        return json.loads(env["PHARMACHAIN_ORG_ROLES"])
    return DbDirectory(engine, seed=DEFAULT_ROLES).all()


def create(env=None, scorer=None):
    env = os.environ if env is None else env
    token = env.get("BRIDGE_TOKEN", "")
    if not token:
        raise RuntimeError("BRIDGE_TOKEN is required (the same value the bridge was started with)")
    secret, dev = env.get("PHARMACHAIN_JWT_SECRET", ""), env.get("PHARMACHAIN_DEV_AUTH") == "1"
    if dev and secret:
        raise RuntimeError("set either PHARMACHAIN_DEV_AUTH=1 or PHARMACHAIN_JWT_SECRET, not both")
    if secret and len(secret) < 32:
        raise RuntimeError("PHARMACHAIN_JWT_SECRET must be at least 32 characters (for example: openssl rand -hex 32)")
    if scorer is None:
        from riskml.infer import RiskScorer  # imported here so tests can inject a scorer without the ML stack
        model_dir = env.get("MODEL_DIR", "../ml/reports/models")
        if not os.path.exists(os.path.join(model_dir, "best_model.joblib")):
            raise RuntimeError(f"no trained model in {model_dir} (set MODEL_DIR; train with python -m riskml.train)")
        scorer = RiskScorer(model_dir)
    engine = make_engine(env.get("DATABASE_URL", "sqlite:///pharmachain.db"))
    if engine.dialect.name != "sqlite" and env.get("PHARMACHAIN_SKIP_MIGRATION_CHECK") != "1":
        from .migrations_check import require_migrated
        require_migrated(engine)
    metadata.create_all(engine)
    directory = (StaticDirectory(json.loads(env["PHARMACHAIN_ORG_ROLES"])) if env.get("PHARMACHAIN_ORG_ROLES")
                 else DbDirectory(engine, seed=DEFAULT_ROLES))
    deps = Deps(engine=engine, audit=AuditLog(engine), bridge=HttpBridge(env.get("BRIDGE_URL", "http://127.0.0.1:8088"), token),
                scorer=scorer, directory=directory, state=restore_feature_state(engine))
    jwt_auth = None
    if dev:
        log.warning("DEVELOPMENT AUTHENTICATION IS ON: any client can claim any organization and role. Never expose this port.")
        auth = DevHeaderAuth()
    elif secret:
        jwt_auth = auth = JwtAuth(engine, secret, int(env.get("PHARMACHAIN_TOKEN_TTL", "1800")))
    else:
        auth = deny_all
    app = create_app(deps, auth=auth)
    if jwt_auth is not None:
        app.include_router(auth_router(jwt_auth, LoginLimiter()))
    pepper = env.get("PHARMACHAIN_SERIAL_PEPPER", "")
    if pepper:
        if len(pepper) < 32:
            raise RuntimeError("PHARMACHAIN_SERIAL_PEPPER must be at least 32 characters (for example: openssl rand -hex 32)")
        svc = SerialService(engine, pepper, env.get("PHARMACHAIN_PUBLIC_URL", "http://127.0.0.1:8000"))
        app.include_router(serial_router(svc, deps.bridge, auth))
    app.include_router(document_router(deps.bridge))
    app.include_router(operations_router(deps.bridge, auth))
    app.include_router(admin_router(engine, directory, deps.bridge, auth))
    return app
