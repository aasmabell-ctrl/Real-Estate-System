#!/usr/bin/env python3
"""Verify each owned database persists a fictional marker across restart."""

from __future__ import annotations

import subprocess
import time


SERVICES = ("identity", "tenancy", "finance", "notifications")
MARKER = "t03-fictional-persistence-check"


def compose(*arguments: str, check: bool = True) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["docker", "compose", *arguments],
        check=check,
        text=True,
        capture_output=True,
    )


def service_python(service: str, code: str) -> None:
    result = compose(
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
        check=False,
    )
    if result.returncode:
        raise AssertionError(result.stderr or result.stdout)


def wait_for_postgres() -> None:
    for _ in range(30):
        result = compose(
            "exec",
            "-T",
            "postgres",
            "pg_isready",
            "-U",
            "dasso_admin",
            "-d",
            "postgres",
            check=False,
        )
        if result.returncode == 0:
            return
        time.sleep(1)
    raise AssertionError("PostgreSQL did not become ready after restart")


def main() -> None:
    setup = f"""
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("CREATE TABLE IF NOT EXISTS t03_persistence_probe (marker text PRIMARY KEY)")
    cursor.execute("DELETE FROM t03_persistence_probe")
    cursor.execute("INSERT INTO t03_persistence_probe (marker) VALUES (%s)", [{MARKER!r}])
"""
    verify = f"""
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("SELECT marker FROM t03_persistence_probe")
    marker = cursor.fetchone()[0]
    if marker != {MARKER!r}:
        raise SystemExit(f"unexpected marker: {{marker!r}}")
"""

    cleanup = """
import os
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")
import django
django.setup()
from django.db import connection
with connection.cursor() as cursor:
    cursor.execute("DROP TABLE IF EXISTS t03_persistence_probe")
"""

    verification_error = None
    cleanup_failures = []
    try:
        for service in SERVICES:
            service_python(service, setup)

        compose("restart", "postgres")
        wait_for_postgres()

        for service in SERVICES:
            service_python(service, verify)
    except Exception as error:  # Cleanup must run for partial setup and failed checks.
        verification_error = error
    finally:
        for service in SERVICES:
            try:
                service_python(service, cleanup)
            except Exception as error:
                cleanup_failures.append(f"{service}: {error}")

    if cleanup_failures:
        cleanup_summary = "; ".join(cleanup_failures)
        if verification_error is not None:
            raise AssertionError(
                f"verification failed: {verification_error}; "
                f"cleanup failed: {cleanup_summary}"
            ) from verification_error
        raise AssertionError(f"cleanup failed: {cleanup_summary}")
    if verification_error is not None:
        raise verification_error

    print("All four owned databases persisted their fictional marker across restart.")


if __name__ == "__main__":
    main()
