"""Exercise private HTTP on a disposable Compose project with ephemeral keys."""

import json
import subprocess
from uuid import uuid4

SENDER = """
import django
import json
import time
from urllib.error import HTTPError
from urllib.error import URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

django.setup()
from service_passes.credentials import issue

key = Ed25519PrivateKey.generate()
print(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode().strip().replace("\\n", "|"), flush=True)
receiver, host = json.loads(input())
for attempt in range(60):
    try:
        with urlopen(Request(f"http://{host}:8000/health/live/", headers={"Host": receiver}), timeout=2):
            break
    except URLError:
        time.sleep(0.5)
else:
    raise SystemExit(f"{receiver} did not start")
request_id = uuid4()
token = issue(key, receiver, request_id)
for credential, expected in [(None, 401), (token, 200), (token, 401),
                             (issue(key, receiver, request_id), 200)]:
    headers = {"Host": receiver, "X-Request-ID": str(request_id)}
    if credential:
        headers["Authorization"] = "Bearer " + credential
    request = Request(f"http://{host}:8000/internal/v1/health/live/", headers=headers)
    try:
        with urlopen(request, timeout=10) as response:
            status = response.status
    except HTTPError as error:
        status = error.code
    if status != expected:
        raise SystemExit(f"{receiver}: expected {expected}, got {status}")
"""


def compose(*args):
    return subprocess.check_output(["docker", "compose", *args], text=True).strip()


def verify(sender, receiver):
    host = f"pass-check-{uuid4().hex}"
    command = [
        "docker",
        "compose",
        "exec",
        "-T",
        "-e",
        "DJANGO_SETTINGS_MODULE=config.settings",
        sender,
        ".venv/bin/python",
        "-c",
        SENDER,
    ]
    with subprocess.Popen(
        command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True
    ) as process:
        try:
            public_key = process.stdout.readline().strip().replace("|", "\n")
            if not public_key.startswith("-----BEGIN PUBLIC KEY-----"):
                raise RuntimeError("Could not generate the ephemeral public key")
            compose(
                "run",
                "--detach",
                "--rm",
                "--no-deps",
                "--name",
                host,
                "-e",
                "SERVICE_PASS_PUBLIC_KEYS=" + json.dumps({sender: public_key}),
                receiver,
                ".venv/bin/python",
                "manage.py",
                "runserver",
                "0.0.0.0:8000",
                "--noreload",
            )
            process.communicate(json.dumps([receiver, host]) + "\n", timeout=60)
            if process.returncode:
                raise RuntimeError(f"Private pass check failed for {receiver}")
        finally:
            if process.poll() is None:
                process.kill()
            subprocess.run(["docker", "rm", "-f", host], stdout=subprocess.DEVNULL)
    print(f"{sender} → {receiver}: missing, valid, replay and fresh retry passed.")


if __name__ == "__main__":
    for receiver in ("identity", "tenancy", "finance", "notifications"):
        compose(
            "exec",
            "-T",
            receiver,
            ".venv/bin/python",
            "manage.py",
            "migrate",
            "service_passes",
            "--noinput",
        )
        verify("finance" if receiver == "identity" else "identity", receiver)
