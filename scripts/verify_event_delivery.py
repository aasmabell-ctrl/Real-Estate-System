"""Run only on a fresh, disposable Compose project with fictional data."""

import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4


def compose(*args):
    return subprocess.check_output(["docker", "compose", *args], text=True).strip()


def shell(service, code):
    return compose(
        "exec",
        "-T",
        service,
        ".venv/bin/python",
        "manage.py",
        "shell",
        "--verbosity",
        "0",
        "-c",
        code,
    )


def configure_keys(sender, key_path, receivers):
    public = shell(
        sender,
        f"""
import os
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, PrivateFormat, PublicFormat, NoEncryption
key = Ed25519PrivateKey.generate()
with os.fdopen(os.open({key_path!r}, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), 'wb') as stream:
    stream.write(key.private_bytes(Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()))
print(key.public_key().public_bytes(Encoding.PEM, PublicFormat.SubjectPublicKeyInfo).decode())
""",
    )
    with TemporaryDirectory() as tmp:
        config = Path(tmp) / "receivers.json"
        config.write_text(
            json.dumps(
                {
                    "services": {
                        name: {
                            "environment": {
                                "SERVICE_PASS_PUBLIC_KEYS": json.dumps({sender: public})
                            }
                        }
                        for name in receivers
                    }
                }
            )
        )
        compose(
            "-f",
            "compose.yaml",
            "-f",
            str(config),
            "up",
            "-d",
            "--no-deps",
            "--force-recreate",
            "--wait",
            *receivers,
        )
    for receiver in receivers:
        shell(
            sender,
            f"""
from time import sleep
from urllib.error import URLError
from urllib.request import urlopen
for attempt in range(30):
    try:
        with urlopen("http://{receiver}:8000/health/live/", timeout=2):
            break
    except URLError:
        sleep(0.5)
else:
    raise RuntimeError("Receiver did not start")
""",
        )


def main():
    for service in ("tenancy", "finance", "notifications"):
        for app in ("service_passes", "delivery"):
            compose(
                "exec",
                "-T",
                service,
                ".venv/bin/python",
                "manage.py",
                "migrate",
                app,
                "--noinput",
            )
    key_path = f"/tmp/{uuid4()}.pem"
    try:
        configure_keys("tenancy", key_path, ("finance", "notifications"))
        aggregate = str(uuid4())
        shell(
            "tenancy",
            f"""
from uuid import uuid4
from django.db import transaction
from django.utils import timezone
from service_passes.delivery.events import publish
with transaction.atomic():
    for version in (1, 2):
        publish(dict(eventId=str(uuid4()), eventType='TenantUpdated', sourceService='tenancy',
            schemaVersion=1, occurredAt=timezone.now().isoformat(), correlationId=str(uuid4()),
            aggregateId={aggregate!r}, aggregateVersion=version, payload=dict(tenantId={aggregate!r})))
""",
        )
        shell(
            "tenancy",
            f"""
import os
from unittest.mock import patch
from service_passes.delivery import transport
from service_passes.delivery.jobs import run_one
from service_passes.delivery.models import Job
os.environ["SERVICE_PASS_PRIVATE_KEY_FILE"] = {key_path!r}
send = transport.send
def lose_ack(delivery):
    send(delivery)
    raise TimeoutError
with patch.object(transport, "send", lose_ack):
    assert run_one("delivery")
job = Job.objects.get(attempts=1)
assert job.status == "pending" and job.last_error == "DELIVERY_FAILED"
""",
        )
        compose("restart", "tenancy")
        shell(
            "tenancy",
            """
from time import sleep
from django.utils import timezone
from service_passes.delivery.models import Job
retry = Job.objects.get(attempts=1)
sleep(max(0, (retry.due - timezone.now()).total_seconds()))
""",
        )
        compose(
            "exec",
            "-T",
            "-e",
            "SERVICE_PASS_PRIVATE_KEY_FILE=" + key_path,
            "tenancy",
            ".venv/bin/python",
            "manage.py",
            "run_jobs",
            "delivery",
        )
        for service in ("finance", "notifications"):
            shell(
                service,
                f"""
from service_passes.delivery.models import Inbox
records = Inbox.objects.filter(stream__aggregate_id={aggregate!r}).order_by('sequence')
assert list(records.values_list('sequence', flat=True)) == [1, 2]
""",
            )
        shell(
            "tenancy",
            f"""
from service_passes.delivery.models import Job
jobs = Job.objects.filter(delivery__stream__aggregate_id={aggregate!r})
assert jobs.filter(status='done').count() == 4
assert jobs.filter(attempts=2).count() == 1
""",
        )
        print("Two consumers, ordered delivery and acknowledgement recovery passed.")
    finally:
        compose("exec", "-T", "tenancy", "rm", "-f", key_path)


if __name__ == "__main__":
    main()
