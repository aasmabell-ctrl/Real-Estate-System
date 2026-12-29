"""Run on a fresh disposable Compose project with fictional accounts only."""

from uuid import uuid4

from verify_event_delivery import compose, configure_keys, shell


def main():
    for service in ("identity", "finance", "tenancy", "notifications"):
        compose(
            "exec",
            "-T",
            service,
            ".venv/bin/python",
            "manage.py",
            "migrate",
            "--noinput",
        )
        shell(
            service,
            """
from django.test import Client
assert Client().get("/health/ready/").json() == {"status": "ok"}
""",
        )
    key = f"/tmp/{uuid4()}.pem"
    job = str(uuid4())
    try:
        configure_keys("identity", key, ("finance",))
        shell(
            "finance",
            f"""
from service_passes.delivery.models import Job
Job.objects.create(id={job!r}, kind="local", key={job!r}, payload={{"amount": 723491}})
""",
        )
        correlation = shell(
            "identity",
            f"""
import os
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.test import Client
from service_passes.delivery.models import Audit
os.environ["SERVICE_PASS_PRIVATE_KEY_FILE"] = {key!r}
client = Client()
path = "/api/v1/jobs/finance/{job}"
assert client.get(path).status_code == 401
user = get_user_model().objects.create_user("monitor-{job}@example.invalid")
client.force_login(user)
assert client.get(path).status_code == 403
user.user_permissions.add(Permission.objects.get(codename="view_job"))
response = client.get(path, HTTP_X_CORRELATION_ID="untrusted")
assert response.json() == {{"service":"finance","jobId":{job!r},"status":"pending"}}
trace = response["X-Correlation-ID"]
assert Audit.objects.get(correlation_id=trace).actor_reference == user.pk
assert client.get(path.replace("finance", "identity")).status_code == 404
print(trace)
""",
        )
        shell(
            "finance",
            f"""
from service_passes.delivery.models import Audit
assert Audit.objects.get(correlation_id={correlation!r}).actor_type == "identity"
""",
        )
        print("Readiness, job permissions and cross-service correlation passed.")
    finally:
        compose("exec", "-T", "identity", "rm", "-f", key)


if __name__ == "__main__":
    main()
