import uuid

from django.contrib.auth import get_user_model
from django.db import models
from django.test import SimpleTestCase


class HealthTests(SimpleTestCase):
    def test_liveness_returns_no_sensitive_details(self):
        response = self.client.get("/health/live/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})


class UserFoundationTests(SimpleTestCase):
    def test_user_primary_key_is_application_generated_uuid(self):
        primary_key = get_user_model()._meta.pk

        self.assertIsInstance(primary_key, models.UUIDField)
        self.assertIs(primary_key.default, uuid.uuid4)
        self.assertFalse(primary_key.editable)
