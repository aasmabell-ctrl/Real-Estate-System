from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import identify_hasher, make_password
from django.db import IntegrityError, connections, transaction
from django.test import SimpleTestCase, TestCase, TransactionTestCase


class AccountTests(SimpleTestCase):
    def test_new_password_uses_argon2id(self):
        user = get_user_model()(email="landlord@example.invalid")
        user.set_password("fictional-test-password")
        self.assertEqual(identify_hasher(user.password).algorithm, "argon2")
        self.assertTrue(user.password.startswith("argon2$argon2id$"))
        self.assertTrue(user.check_password("fictional-test-password"))
        self.assertFalse(user.check_password("incorrect-password"))


class EmailIdentityTests(TestCase):
    def test_email_identifies_the_same_landlord_across_case_and_whitespace(self):
        users = get_user_model().objects
        user = users.create_user(email="  Owner@Example.Invalid  ")
        self.assertEqual(user.email, "owner@example.invalid")
        self.assertEqual(users.get_by_natural_key(" OWNER@example.invalid "), user)
        with self.assertRaises(IntegrityError), transaction.atomic():
            users.create(email="OWNER@example.invalid")

    def test_database_rejects_noncanonical_bulk_writes(self):
        user = get_user_model()
        user.objects.create(email="owner@example.invalid")
        for email in (
            "",
            " Owner@example.invalid ",
            "OWNER@example.invalid",
            "\towner@example.invalid\t",
            "\u00a0owner@example.invalid\u00a0",
            "bad-address",
        ):
            with (
                self.subTest(email=email),
                self.assertRaises(IntegrityError),
                transaction.atomic(),
            ):
                user.objects.bulk_create([user(email=email)])

    def test_all_python_whitespace_is_rejected_by_direct_writes(self):
        user = get_user_model()
        for char in map(chr, range(0x3100)):
            if char.isspace():
                with (
                    self.subTest(codepoint=ord(char)),
                    self.assertRaises(IntegrityError),
                    transaction.atomic(),
                ):
                    user.objects.bulk_create(
                        [user(email=f"{char}owner@example.invalid")]
                    )

    def test_legacy_password_is_upgraded_only_after_verification(self):
        users = get_user_model().objects
        legacy = make_password("fictional-test-password", hasher="pbkdf2_sha256")
        user = users.create(email="owner@example.invalid", password=legacy)
        self.assertFalse(user.check_password("incorrect-password"))
        self.assertEqual(users.get(pk=user.pk).password, legacy)
        self.assertTrue(user.check_password("fictional-test-password"))
        self.assertTrue(users.get(pk=user.pk).password.startswith("argon2$argon2id$"))

    async def test_async_lookup_normalizes_email(self):
        users = get_user_model().objects
        user = await users.acreate(email="owner@example.invalid")
        self.assertEqual(
            await users.aget_by_natural_key("\tOwner@example.invalid "), user
        )

    def test_password_survives_storage(self):
        users = get_user_model().objects
        user = users.create_user("owner@example.invalid", "fictional-test-password")
        saved = users.get(pk=user.pk)
        self.assertTrue(saved.password.startswith("argon2$argon2id$"))
        self.assertTrue(saved.check_password("fictional-test-password"))
        self.assertFalse(saved.check_password("incorrect-password"))


class ConcurrentAccountTests(TransactionTestCase):
    def test_only_one_normalized_email_can_be_created(self):
        barrier = Barrier(2, timeout=10)

        def create(email):
            try:
                barrier.wait()
                get_user_model().objects.create_user(email)
                return True
            except IntegrityError:
                return False
            finally:
                connections.close_all()

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(
                pool.map(create, ["Owner@example.invalid", " owner@example.invalid "])
            )
        self.assertCountEqual(results, [True, False])
