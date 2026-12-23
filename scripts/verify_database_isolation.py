#!/usr/bin/env python3
"""Verify T03 database ownership through the running Compose services."""

from __future__ import annotations

import subprocess
import sys


DATABASES = {
    "identity": ("dasso_identity", "dasso_identity"),
    "tenancy": ("dasso_tenancy", "dasso_tenancy"),
    "finance": ("dasso_finance", "dasso_finance"),
    "notifications": ("dasso_notifications", "dasso_notifications"),
}
MAINTENANCE_DATABASES = ("postgres", "template1")


def compose_exec(service: str, code: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            "docker",
            "compose",
            "exec",
            "-T",
            service,
            "uv",
            "run",
            "--locked",
            "--no-sync",
            "python",
            "-c",
            code,
        ],
        check=False,
        text=True,
        capture_output=True,
    )


def verify_owned_database(service: str, database: str, role: str) -> None:
    code = f"""
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("SELECT current_database(), current_user")
    actual = cursor.fetchone()
    cursor.execute(
        "SELECT rolcanlogin, rolsuper, rolcreatedb, rolcreaterole, "
        "rolinherit, rolreplication FROM pg_roles WHERE rolname = current_user"
    )
    capabilities = cursor.fetchone()
expected = ({database!r}, {role!r})
if actual != expected:
    raise SystemExit(f"expected {{expected!r}}, got {{actual!r}}")
if capabilities != (True, False, False, False, False, False):
    raise SystemExit(f"unexpected role capabilities: {{capabilities!r}}")
print(f"{service}: {{actual[0]}} as {{actual[1]}}")
"""
    result = compose_exec(service, code)
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)
    print(result.stdout.strip())


def verify_cross_database_denied(
    service: str, role: str, forbidden_database: str
) -> None:
    code = f"""
from pathlib import Path
import psycopg
password = Path("/run/secrets/{service}_db_password").read_text().strip()
try:
    psycopg.connect(
        host="postgres",
        port=5432,
        dbname={forbidden_database!r},
        user={role!r},
        password=password,
        connect_timeout=3,
    )
except psycopg.OperationalError as error:
    if "permission denied for database" not in str(error):
        raise
    print("denied")
else:
    raise SystemExit("cross-database connection unexpectedly succeeded")
"""
    result = compose_exec(service, code)
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)
    print(f"{service} -> {forbidden_database}: {result.stdout.strip()}")


def main() -> int:
    items = list(DATABASES.items())
    for service, (database, role) in items:
        verify_owned_database(service, database, role)

    for service, (owned_database, role) in items:
        candidate_databases = [database for _, (database, _) in items]
        candidate_databases.extend(MAINTENANCE_DATABASES)
        for candidate_database in candidate_databases:
            if candidate_database != owned_database:
                verify_cross_database_denied(service, role, candidate_database)

    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except AssertionError as error:
        print(error, file=sys.stderr)
        raise SystemExit(1) from error
