import json
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Permission
from django.db import OperationalError, transaction
from django.test import RequestFactory, TestCase, override_settings
from service_passes.credentials import _issue
from service_passes.delivery.audit import record
from service_passes.delivery.jobs import run_one
from service_passes.delivery.models import Audit, Job
from service_passes.delivery.monitoring import private_status


class MonitoringTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user("owner@example.invalid")
        self.job = Job.objects.create(
            kind="local",
            key="private-key",
            payload={"amount": 773321},
            last_error="private-error",
        )
        self.path = f"/api/v1/jobs/identity/{self.job.pk}"

    def test_permission_and_safe_output(self):
        self.assertEqual(self.client.get(self.path).status_code, 401)
        self.client.force_login(self.user)
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.user.user_permissions.add(Permission.objects.get(codename="view_job"))
        with (
            self.assertLogs("dasso.audit") as logs,
            self.captureOnCommitCallbacks(execute=True),
        ):
            response = self.client.get(
                self.path,
                HTTP_X_CORRELATION_ID="private-header",
                HTTP_AUTHORIZATION="Bearer private-secret",
            )
        self.assertEqual(
            response.json(),
            {"service": "identity", "jobId": str(self.job.pk), "status": "pending"},
        )
        self.assertIn("no-store", response["Cache-Control"])
        correlation = response["X-Correlation-ID"]
        self.assertEqual(
            Audit.objects.get(correlation_id=correlation).actor_reference, self.user.pk
        )
        line = json.loads(logs.records[-1].message)
        self.assertEqual(
            line,
            {
                "service": "identity",
                "action": "job.read",
                "outcome": "ok",
                "correlationId": correlation,
            },
        )
        self.assertNotIn(str(self.user.pk), logs.output[-1])
        self.assertEqual(
            self.client.get(self.path.replace("identity", "unknown")).status_code, 404
        )
        self.assertEqual(
            self.client.get(
                self.path.replace(str(self.job.pk), str(uuid4()))
            ).status_code,
            404,
        )
        self.assertEqual(self.client.get("/api/v1/audit/").status_code, 404)
        self.assertFalse(self.user.has_perm("delivery.view_audit"))

    def test_private_scope_and_correlation(self):
        key = Ed25519PrivateKey.generate()
        correlation = uuid4()
        token = _issue(
            key, "finance", correlation, "jobs.read", {"job": str(self.job.pk)}
        )
        request = RequestFactory().get(
            "/",
            HTTP_AUTHORIZATION=f"Bearer {token}",
            HTTP_X_REQUEST_ID=str(correlation),
        )
        with override_settings(
            SERVICE_NAME="finance",
            SERVICE_PASS_PUBLIC_KEYS={"identity": key.public_key()},
        ):
            self.assertEqual(private_status(request, uuid4()).status_code, 403)
            response = private_status(request, self.job.pk)
            self.assertEqual(response.status_code, 200)
            self.assertEqual(request.correlation, correlation)
            self.assertEqual(private_status(request, self.job.pk).status_code, 401)
        self.assertEqual(
            Audit.objects.get(correlation_id=correlation).actor_type, "identity"
        )

    def test_readiness_and_rollback(self):
        self.assertEqual(self.client.get("/health/ready/").json(), {"status": "ok"})
        with patch.object(
            Job.objects, "exists", side_effect=OperationalError("private-error")
        ):
            response = self.client.get("/health/ready/")
            self.assertEqual(response.status_code, 503)
            self.assertEqual(response.json(), {"status": "unavailable"})
        with self.assertRaises(RuntimeError), transaction.atomic():
            record("job.run", uuid4(), "ok")
            raise RuntimeError
        self.assertFalse(Audit.objects.exists())
        with self.assertRaises(ValueError):
            record("private-secret", uuid4(), "ok")

    def test_worker_trace_is_independent_of_job_reference(self):
        with (
            override_settings(JOB_HANDLERS={"local": lambda payload: None}),
            self.assertLogs("dasso.audit") as logs,
            self.captureOnCommitCallbacks(execute=True),
        ):
            self.assertTrue(run_one("local"))
        row = Audit.objects.get(action="job.run")
        self.assertEqual(row.entity_reference, self.job.pk)
        self.assertNotEqual(row.correlation_id, self.job.pk)
        self.assertEqual(
            json.loads(logs.records[0].message)["correlationId"],
            str(row.correlation_id),
        )
        self.assertNotIn(str(self.job.pk), logs.output[0])
