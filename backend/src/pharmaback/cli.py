"""User administration: python -m pharmaback.cli <command> (uses DATABASE_URL and PHARMACHAIN_ORG_ROLES like the backend)."""
from __future__ import annotations

import argparse
import getpass
import json
import os
import sys

from .auth import create_user, list_users, set_active
from .db import metadata
from .main import DEFAULT_ROLES, make_engine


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
    a = ap.parse_args(argv)

    engine = make_engine(env.get("DATABASE_URL", "sqlite:///pharmachain.db"))
    metadata.create_all(engine)
    roles = json.loads(env["PHARMACHAIN_ORG_ROLES"]) if env.get("PHARMACHAIN_ORG_ROLES") else DEFAULT_ROLES
    try:
        if a.cmd == "create-user":
            if a.password_env:
                pw = env.get(a.password_env, "")
            else:
                pw = getpass.getpass("Password: ")
                if getpass.getpass("Repeat: ") != pw:
                    print("error: passwords differ", file=sys.stderr)
                    return 1
            create_user(engine, a.username, a.org, a.role, pw, roles)
            print(f"created {a.username} ({a.org}, {a.role})")
        elif a.cmd in ("deactivate-user", "activate-user"):
            set_active(engine, a.username, a.cmd == "activate-user")
            print(f"{a.username}: {'active' if a.cmd == 'activate-user' else 'inactive'}")
        else:
            for u in list_users(engine):
                print(f"{u['username']}\t{u['org']}\t{u['role']}\t{'active' if u['active'] else 'inactive'}")
    except ValueError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
