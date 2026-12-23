#!/usr/bin/env python3
"""Verify T03 local ingress and unpublished service/database ports."""

from __future__ import annotations

import json
import subprocess
import urllib.error
import urllib.request


SERVICE_ROUTES = (
    "/dev/identity/health/live/",
    "/dev/tenancy/health/live/",
    "/dev/finance/health/live/",
    "/dev/notifications/health/live/",
)
SERVICE_NAMES = ("identity", "tenancy", "finance", "notifications")
UNPUBLISHED_PORTS = (
    ("postgres", 5432),
    ("frontend", 5173),
    ("identity", 8000),
    ("tenancy", 8000),
    ("finance", 8000),
    ("notifications", 8000),
)


def fetch(base_url: str, path: str) -> tuple[int, bytes]:
    try:
        with urllib.request.urlopen(f"{base_url}{path}", timeout=3) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as error:
        return error.code, error.read()


def resolve_compose_port(service: str, port: int) -> str:
    result = subprocess.run(
        ["docker", "compose", "port", service, str(port)],
        check=False,
        text=True,
        capture_output=True,
    )
    if result.returncode not in (0, 1):
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout.strip()


def compose_port_is_published(service: str, port: int) -> bool:
    resolved_port = resolve_compose_port(service, port)
    return bool(resolved_port) and not resolved_port.endswith(":0")


def main() -> None:
    caddy_endpoint = resolve_compose_port("caddy", 8080)
    assert compose_port_is_published("caddy", 8080), "Caddy port is not published"
    base_url = f"http://{caddy_endpoint}"

    status, body = fetch(base_url, "/")
    assert status == 200, (status, body)
    assert b"DASSO" in body, body

    for route in SERVICE_ROUTES:
        status, body = fetch(base_url, route)
        assert status == 200, (route, status, body)
        assert json.loads(body) == {"status": "ok"}, (route, body)

    rejected_routes = ["/dev/unknown/health/live/"]
    for service in SERVICE_NAMES:
        rejected_routes.extend(
            (
                f"/dev/{service}/not-intended/",
                f"/dev/{service}/health/live/extra",
            )
        )

    for route in rejected_routes:
        status, body = fetch(base_url, route)
        assert (status, body) == (404, b"Not found"), (route, status, body)

    for service, port in UNPUBLISHED_PORTS:
        assert not compose_port_is_published(
            service, port
        ), f"{service} port {port} is unexpectedly published"

    print("Caddy routes passed; service, frontend and database ports are unpublished.")


if __name__ == "__main__":
    main()
