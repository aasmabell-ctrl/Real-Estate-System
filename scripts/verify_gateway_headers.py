"""Exercise the real Caddyfile against isolated, fictional header receivers."""

import json
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from verify_local_routes import SERVICE_NAMES


RECEIVER = """
import json
import os
from http.server import BaseHTTPRequestHandler, HTTPServer

class Receiver(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(json.dumps([os.environ["SERVICE"], self.path, list(self.headers.keys())]).encode())

HTTPServer(("", 8000), Receiver).serve_forever()
"""


def docker(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


def main():
    name = f"dasso-headers-{uuid.uuid4().hex}"
    config = Path(__file__).resolve().parents[1] / "infrastructure/caddy/Caddyfile"
    docker("network", "create", name)
    containers = []
    try:
        for service in SERVICE_NAMES:
            containers.append(
                docker(
                    "run",
                    "-d",
                    "--rm",
                    "--network",
                    name,
                    "--network-alias",
                    service,
                    "-e",
                    f"SERVICE={service}",
                    "python:3.13-slim",
                    "python",
                    "-c",
                    RECEIVER,
                )
            )
        containers.append(
            docker(
                "run",
                "-d",
                "--rm",
                "--network",
                name,
                "-p",
                "127.0.0.1::8080",
                "-v",
                f"{config}:/etc/caddy/Caddyfile:ro",
                "caddy:2.10.2-alpine",
            )
        )
        address = docker("port", containers[-1], "8080")
        for service in SERVICE_NAMES:
            request = urllib.request.Request(
                f"http://{address}/dev/{service}/health/live/",
                headers={
                    "X-User-ID": "fictional",
                    "Authorization": "Bearer fictional",
                    "X-Forwarded-User": "fictional",
                    "X-Session-Token": "fictional",
                    "Forwarded": "for=192.0.2.1",
                    "Cookie": "sessionid=fictional",
                    "X-Custom-Identity": "fictional",
                },
            )
            for attempt in range(30):
                try:
                    with urllib.request.urlopen(request, timeout=3) as response:
                        receiver, path, headers = json.load(response)
                    break
                except (urllib.error.URLError, ConnectionError):
                    if attempt == 29:
                        raise
                    time.sleep(0.2)
            unexpected = {key.lower() for key in headers} - {
                "host",
                "user-agent",
                "accept-encoding",
                "connection",
            }
            if receiver != service or path != "/health/live/" or unexpected:
                raise AssertionError(
                    f"{service}: {path}, unexpected headers: {unexpected}"
                )
            print(f"{service}: upstream header check passed")
    finally:
        for container in reversed(containers):
            subprocess.run(["docker", "stop", container], check=False)
        docker("network", "rm", name)


if __name__ == "__main__":
    main()
