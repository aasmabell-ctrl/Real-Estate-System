from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier
from uuid import uuid4

import jwt
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.db import connections
from django.test import Client, TransactionTestCase, override_settings
from service_passes.credentials import issue


class PassTests(TransactionTestCase):
    def setUp(self):
        self.key = Ed25519PrivateKey.generate()
        self.request_id = uuid4()
        self.settings_override = override_settings(
            SERVICE_PASS_PUBLIC_KEYS={"finance": self.key.public_key()}
        )
        self.settings_override.enable()
        self.addCleanup(self.settings_override.disable)

    def issue(self, audience="identity"):
        with override_settings(SERVICE_NAME="finance"):
            return issue(self.key, audience, self.request_id)

    def send(self, token, request_id=None):
        return (
            Client()
            .get(
                "/internal/v1/health/live/",
                HTTP_AUTHORIZATION=f"Bearer {token}",
                HTTP_X_REQUEST_ID=str(request_id or self.request_id),
            )
            .status_code
        )

    def test_pass_is_single_use_and_retry_keeps_request_id(self):
        token = self.issue()
        self.assertEqual(self.send(token), 200)
        self.assertEqual(self.send(token), 401)
        self.assertEqual(self.send(self.issue()), 200)

    def test_rejects_wrong_recipient_request_and_signature(self):
        self.assertEqual(self.send(self.issue("tenancy")), 401)
        self.assertEqual(self.send(self.issue(), uuid4()), 401)
        self.assertEqual(self.send("bad-token"), 401)
        with override_settings(SERVICE_PASS_PUBLIC_KEYS={}):
            self.assertEqual(self.send(self.issue()), 401)
        with override_settings(
            SERVICE_PASS_PUBLIC_KEYS={
                "finance": Ed25519PrivateKey.generate().public_key()
            }
        ):
            self.assertEqual(self.send(self.issue()), 401)

    def test_rejects_wrong_scope_and_lifetime(self):
        now = int(datetime.now(UTC).timestamp())
        claims = {
            "iss": "finance",
            "aud": "identity",
            "iat": now,
            "exp": now + 60,
            "scope": "health.live",
            "request_id": str(self.request_id),
            "jti": str(uuid4()),
        }
        for changes, status in [
            ({"scope": "other"}, 403),
            ({"exp": now + 61}, 401),
            ({"iat": now - 65, "exp": now - 5}, 401),
            ({"iat": now + 10, "exp": now + 70}, 401),
            ({"aud": ["identity", "finance"]}, 401),
            ({"iss": "tenancy"}, 401),
        ]:
            token = jwt.encode(
                claims | changes,
                self.key,
                algorithm="EdDSA",
                headers={"typ": "dasso-service+jwt"},
            )
            self.assertEqual(self.send(token), status)

    def test_concurrent_pass_use_only_succeeds_once(self):
        token = self.issue()
        barrier = Barrier(2, timeout=10)

        def send():
            try:
                barrier.wait()
                return self.send(token)
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(lambda _: send(), range(2)))
        self.assertCountEqual(results, [200, 401])
