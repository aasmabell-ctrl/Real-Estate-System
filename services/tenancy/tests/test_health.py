from django.test import SimpleTestCase


class HealthTests(SimpleTestCase):
    def test_liveness_returns_no_sensitive_details(self):
        response = self.client.get("/health/live/")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json(), {"status": "ok"})
