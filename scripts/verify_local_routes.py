#!/usr/bin/env python3
"""Verify T03 local ingress and unpublished service/database ports."""

from __future__ import annotations

import json
import subprocess
import time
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


def fetch(base_url: str, path: str, method: str = "GET") -> tuple[int, bytes]:
    request = urllib.request.Request(
        f"{base_url}{path}",
        method=method,
        headers={"X-User-ID": "fictional", "Authorization": "Bearer fictional"},
    )
    try:
        with urllib.request.urlopen(request, timeout=3) as response:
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
        # Compose reports running containers before Django starts listening.
        for attempt in range(15):
            status, body = fetch(base_url, route)
            if status != 502 or attempt == 14:
                break
            time.sleep(1)
        assert status == 200, (route, status, body)
        assert json.loads(body) == {"status": "ok"}, (route, body)

    status, body = fetch(base_url, "/api/v1/auth/session")
    assert status == 401, (status, body)
    assert json.loads(body)["status"] == 401

    for route in ("login", "password/request", "password/reset", "2fa/authenticate"):
        path = f"/api/v1/auth/{route}"
        assert fetch(base_url, path, "POST")[0] == 403, path
        assert fetch(base_url, path, "GET") == (404, b"Not found"), path
    assert fetch(base_url, "/api/v1/auth/session", "DELETE")[0] == 403
    assert fetch(base_url, "/api/v1/auth/session", "POST") == (404, b"Not found")
    assert fetch(base_url, "/api/v1/auth/signup", "POST") == (404, b"Not found")

    job = "00000000-0000-4000-8000-000000000001"
    for service in SERVICE_NAMES:
        path = f"/api/v1/jobs/{service}/{job}"
        assert fetch(base_url, path)[0] == 401
        assert fetch(base_url, path, "POST") == (404, b"Not found")
    rejected_routes = [
        f"/internal/v1/jobs/{job}",
        f"/api/v1/jobs/unknown/{job}",
        "/api/v1/jobs/finance/not-a-uuid",
        "/api/v1/audit/",
        "/dev/finance/health/ready/",
        "/dev/unknown/health/live/",
        "/api/v1/auth/signup",
        "/api/v1/auth/login",
        "/api/v1/auth/session/extra",
        "/api/v1/auth/session?extra=1",
        "/api/v1/auth/session/",
        "/api/v1/session",
        "/internal/v1/session",
        "/internal/v1/health/live/",
        "/internal/v1/events/",
        "/api/v1/tenants/unknown",
    ]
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
