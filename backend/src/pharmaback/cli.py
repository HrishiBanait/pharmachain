"""Administration: python -m pharmaback.cli <command> (uses DATABASE_URL and PHARMACHAIN_ORG_ROLES like the backend)."""
from __future__ import annotations

import argparse
import getpass
import os
import sys

from .auth import create_user, list_users, set_active
from .db import metadata
from .directory import DbDirectory
from .documents import sha256_file
from .main import make_engine, resolve_roles


def main(argv=None, env=None) -> int:
    env = os.environ if env is None else env
    ap = argparse.ArgumentParser(prog="pharmaback.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-user")
    c.add_argument("--username", required=True)
    c.add_argument("--org", required=True, help="MSP ID, for example AuditorMSP")
    c.add_argument("--role", required=True)
    c.add_argument("--password-env", help="read the password from this environment variable instead of prompting")
    for name in ("deactivate-user", "activate-user"):
        sub.add_parser(name).add_argument("--username", required=True)
    sub.add_parser("list-users")
    sub.add_parser("list-orgs")
    o = sub.add_parser("set-org")
    o.add_argument("--org", required=True)
    o.add_argument("--role", required=True)
    sub.add_parser("hash-file", help="print the SHA-256 to register as a batch's docHash").add_argument("path")
    a = ap.parse_args(argv)

    if a.cmd == "hash-file":
        try:
            print(sha256_file(a.path))
            return 0
        except OSError as e:
            print(f"error: {e}", file=sys.stderr)
            return 1

    engine = make_engine(env.get("DATABASE_URL", "sqlite:///pharmachain.db"))
    if engine.dialect.name != "sqlite" and env.get("PHARMACHAIN_SKIP_MIGRATION_CHECK") != "1":
        from .migrations_check import require_migrated
        require_migrated(engine)
    metadata.create_all(engine)
    try:
        if a.cmd == "create-user":
            if a.password_env:
                pw = env.get(a.password_env, "")
            else:
                pw = getpass.getpass("Password: ")
                if getpass.getpass("Repeat: ") != pw:
                    print("error: passwords differ", file=sys.stderr)
                    return 1
            create_user(engine, a.username, a.org, a.role, pw, resolve_roles(env, engine))
            print(f"created {a.username} ({a.org}, {a.role})")
        elif a.cmd in ("deactivate-user", "activate-user"):
            set_active(engine, a.username, a.cmd == "activate-user")
            print(f"{a.username}: {'active' if a.cmd == 'activate-user' else 'inactive'}")
        elif a.cmd == "set-org":
            DbDirectory(engine, seed=None).set_role(a.org, a.role)
            print(f"{a.org}: {a.role}")
        elif a.cmd == "list-orgs":
            for org, role in sorted(resolve_roles(env, engine).items()):
                print(f"{org}\t{role}")
        else:
            for u in list_users(engine):
                print(f"{u['username']}\t{u['org']}\t{u['role']}\t{'active' if u['active'] else 'inactive'}")
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
