import time
from concurrent.futures import ThreadPoolExecutor
from io import StringIO
from threading import Barrier
from unittest.mock import patch

from allauth.account.models import EmailAddress
from allauth.headless.account.inputs import ResetPasswordInput
from allauth.mfa.recovery_codes.internal.auth import RecoveryCodes
from allauth.mfa.totp.internal.auth import (
    TOTP,
    format_hotp_value,
    generate_totp_secret,
    hotp_value,
)
from cryptography.fernet import Fernet
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.cache import cache
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import connections
from django.db.models.signals import post_save
from django.test import Client, TestCase, TransactionTestCase, override_settings


@override_settings(MFA_ENCRYPTION_KEY=Fernet.generate_key())
class BrowserAuthTests(TestCase):
    def setUp(self):
        cache.clear()
        self.email = "landlord@example.invalid"
        self.password = "fictional-only-passphrase"
        self.user = get_user_model().objects.create_user(self.email, self.password)
        EmailAddress.objects.create(
            user=self.user, email=self.email, verified=True, primary=True
        )
        self.secret = generate_totp_secret()
        TOTP.activate(self.user, self.secret)
        self.codes = RecoveryCodes.activate(self.user).get_unused_codes()
        self.browser = Client(enforce_csrf_checks=True)
        self.browser.get("/api/v1/auth/session", secure=True)

    def post(self, route, **data):
        return self.browser.post(
            f"/api/v1/auth/{route}",
            data,
            content_type="application/json",
            secure=True,
            HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=self.browser.cookies["csrftoken"].value,
        )

    def login(self):
        response = self.post("login", email=self.email, password=self.password)
        self.assertEqual(response.status_code, 401)
        self.assertTrue(
            any(
                flow["id"] == "mfa_authenticate"
                for flow in response.json()["data"]["flows"]
            )
        )

    def test_login_totp_logout(self):
        self.login()
        self.assertEqual(
            self.browser.get("/api/v1/auth/session", secure=True).status_code, 401
        )
        self.assertNotEqual(
            self.post("2fa/authenticate", code="invalid").status_code, 200
        )
        code = format_hotp_value(hotp_value(self.secret, int(time.time()) // 30))
        self.assertEqual(self.post("2fa/authenticate", code=code).status_code, 200)
        cookie = self.browser.cookies["sessionid"]
        self.assertTrue(cookie["secure"] and cookie["httponly"])
        self.assertEqual(cookie["samesite"], "Lax")
        old = cookie.value
        response = self.browser.delete(
            "/api/v1/auth/session",
            secure=True,
            HTTP_ORIGIN="https://testserver",
            HTTP_X_CSRFTOKEN=self.browser.cookies["csrftoken"].value,
        )
        self.assertEqual(response.status_code, 401)
        self.browser.cookies["sessionid"] = old
        self.assertEqual(
            self.browser.get("/api/v1/auth/session", secure=True).status_code, 401
        )

    def test_recovery_code_is_single_use(self):
        self.login()
        self.assertEqual(
            self.post("2fa/authenticate", code=self.codes[0]).status_code, 200
        )
        self.browser = Client(enforce_csrf_checks=True)
        self.browser.get("/api/v1/auth/session", secure=True)
        self.login()
        self.assertNotEqual(
            self.post("2fa/authenticate", code=self.codes[0]).status_code, 200
        )

    def test_mfa_credentials_are_encrypted_at_rest(self):
        records = self.user.authenticator_set
        secret = records.get(type="totp").data["secret"]
        seed = records.get(type="recovery_codes").data["seed"]
        from django.conf import settings

        cipher = Fernet(settings.MFA_ENCRYPTION_KEY)
        self.assertEqual(cipher.decrypt(secret.encode()).decode(), self.secret)
        self.assertTrue(cipher.decrypt(seed.encode()))

    def test_csrf_and_closed_routes(self):
        self.assertEqual(
            self.browser.post(
                "/api/v1/auth/login", secure=True, HTTP_ORIGIN="https://testserver"
            ).status_code,
            403,
        )
        self.assertEqual(
            self.browser.post("/api/v1/auth/login", secure=True).status_code, 403
        )
        for route in ("signup", "provider/redirect", "token/refresh"):
            self.assertEqual(self.post(route).status_code, 404)

    def test_login_throttled(self):
        for _ in range(12):
            result = self.post("login", email=self.email, password="wrong")
            if result.status_code == 429:
                break
        self.assertEqual(result.status_code, 429)

    def test_missing_mfa_blocks_login(self):
        self.user.authenticator_set.all().delete()
        result = self.post("login", email=self.email, password=self.password)
        self.assertNotEqual(result.status_code, 200)
        self.assertEqual(
            self.browser.get("/api/v1/auth/session", secure=True).status_code, 401
        )

    def test_expired_session_is_rejected(self):
        self.login()
        self.post("2fa/authenticate", code=self.codes[0])
        session = self.browser.session
        session.set_expiry(-1)
        session.save()
        self.assertEqual(
            self.browser.get("/api/v1/auth/session", secure=True).status_code, 401
        )

    def test_provisioning_requires_valid_code_and_only_runs_once(self):
        self.user.delete()
        output = StringIO()
        with (
            patch("sys.stdin.isatty", return_value=True),
            patch("sys.stdout.isatty", return_value=True),
            patch("builtins.input", return_value=self.email),
            patch(
                "accounts.management.commands.provision_landlord.generate_totp_secret",
                return_value=self.secret,
            ),
            patch("accounts.management.commands.provision_landlord.getpass") as prompt,
        ):
            prompt.side_effect = [self.password, self.password, "invalid"]
            with self.assertRaises(CommandError):
                call_command("provision_landlord", stdout=output)
            self.assertFalse(get_user_model().objects.exists())
            code = format_hotp_value(hotp_value(self.secret, int(time.time()) // 30))
            prompt.side_effect = [self.password, self.password, code]
            call_command("provision_landlord", stdout=output)
            with self.assertRaises(CommandError):
                call_command("provision_landlord", stdout=output)
        self.login()

    def test_unknown_email_has_same_response_without_mail(self):
        unknown = self.post("password/request", email="other@example.invalid")
        self.assertEqual(len(mail.outbox), 0)
        known = self.post("password/request", email=self.email)
        self.assertEqual(unknown.status_code, known.status_code)
        self.assertEqual(unknown.json(), known.json())
        self.assertEqual(len(mail.outbox), 1)

    def test_reset_invalidates_existing_session(self):
        self.login()
        self.assertEqual(
            self.post("2fa/authenticate", code=self.codes[0]).status_code, 200
        )
        original = self.browser
        self.browser = Client(enforce_csrf_checks=True)
        self.browser.get("/api/v1/auth/session", secure=True)
        self.post("password/request", email=self.email)
        self.assertEqual(len(mail.outbox), 1)
        code = mail.outbox[0].body.split("window.")[1].strip().splitlines()[0]
        self.post(
            "password/reset", key="wrong", password="different-fictional-passphrase"
        )
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password(self.password))
        self.post("password/reset", key=code, password="different-fictional-passphrase")
        self.user.refresh_from_db()
        self.assertTrue(self.user.check_password("different-fictional-passphrase"))
        self.assertEqual(
            original.get("/api/v1/auth/session", secure=True).status_code, 401
        )
        self.assertEqual(
            self.browser.get("/api/v1/auth/session", secure=True).status_code, 401
        )


class ConcurrentResetTests(TransactionTestCase):
    def test_one_code_changes_the_password_only_once(self):
        users = get_user_model()
        user = users.objects.create_user(
            "owner@example.invalid", "fictional-initial-password"
        )
        EmailAddress.objects.create(
            user=user, email=user.email, verified=True, primary=True
        )
        browser = Client()
        browser.post(
            "/api/v1/auth/password/request",
            {"email": user.email},
            content_type="application/json",
        )
        code = mail.outbox[0].body.split("window.")[1].strip().splitlines()[0]
        barrier = Barrier(2, timeout=10)
        clean = ResetPasswordInput.clean
        writes = []

        def synchronize(form):
            result = clean(form)
            barrier.wait()
            return result

        def record(sender, instance, **kwargs):
            writes.append(instance.password)

        def reset(password):
            client = Client()
            client.cookies = browser.cookies.copy()
            try:
                return client.post(
                    "/api/v1/auth/password/reset",
                    {"key": code, "password": password},
                    content_type="application/json",
                ).status_code
            finally:
                connections.close_all()

        post_save.connect(record, sender=users)
        try:
            with (
                patch.object(ResetPasswordInput, "clean", synchronize),
                ThreadPoolExecutor(max_workers=2) as pool,
            ):
                results = list(
                    pool.map(
                        reset, ["first-fictional-password", "second-fictional-password"]
                    )
                )
        finally:
            post_save.disconnect(record, sender=users)
        self.assertEqual(len(writes), 1)
        self.assertEqual(users.objects.get(pk=user.pk).password, writes[0])
        self.assertCountEqual(results, [401, 409])
