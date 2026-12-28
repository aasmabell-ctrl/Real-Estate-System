from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Barrier
from unittest.mock import patch
from uuid import uuid4

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from django.core.management import call_command
from django.core.management.base import CommandError
from django.db import IntegrityError, connections, transaction
from django.test import RequestFactory, TransactionTestCase, override_settings
from django.utils import timezone
from service_passes.credentials import issue, issue_delivery
from service_passes.delivery.events import (
    Conflict,
    accept,
    advance,
    encode,
    once,
    publish,
)
from service_passes.delivery.jobs import (
    claim,
    enqueue,
    retry_failed,
    run_local,
    run_one,
)
from service_passes.delivery.models import (
    Delivery,
    Inbox,
    Job,
    Outbox,
    RequestKey,
    Retry,
    Stream,
)
from service_passes.delivery.views import receive


def event(revision=1, aggregate=None, name="TenantUpdated"):
    aggregate = str(aggregate or uuid4())
    payload = {"tenantId": aggregate}
    if name != "TenantUpdated":
        related = "tenancyId" if name == "ContractApproved" else "tenantId"
        payload = {related: str(uuid4()), "contractVersionId": aggregate}
    return {
        "eventId": str(uuid4()),
        "eventType": name,
        "sourceService": "tenancy",
        "occurredAt": timezone.now().isoformat(),
        "schemaVersion": 1,
        "correlationId": str(uuid4()),
        "aggregateId": aggregate,
        "aggregateVersion": revision,
        "payload": payload,
    }


def parallel(operation):
    barrier = Barrier(2, timeout=10)

    def worker():
        try:
            barrier.wait()
            return operation()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(2) as pool:
        return list(pool.map(lambda _: worker(), range(2)))


@override_settings(SERVICE_NAME="tenancy")
class DeliveryTests(TransactionTestCase):
    def test_publication_rolls_back_with_local_change(self):
        message = event()
        with self.assertRaises(RuntimeError):
            publish(message)
        with self.assertRaises(RuntimeError), transaction.atomic():
            Job.objects.create(kind="local", key="change", payload={})
            publish(message)
            raise RuntimeError
        for table in (Job, Delivery, Outbox, Stream):
            self.assertFalse(table.objects.exists())
        with transaction.atomic():
            publish(message)
        self.assertEqual(Delivery.objects.count(), 2)
        self.assertEqual(Job.objects.count(), 2)

    def test_consumer_sequences_are_independent_of_revision(self):
        aggregate = uuid4()
        with transaction.atomic():
            for i, name in enumerate(
                ("ContractApproved", "SigningRequested", "ContractSigned"), 1
            ):
                publish(event(i, aggregate, name))
        self.assertEqual(
            list(
                Delivery.objects.order_by("stream__consumer", "sequence").values_list(
                    "stream__consumer", "sequence", "event__revision"
                )
            ),
            [("finance", 1, 1), ("notifications", 1, 2), ("notifications", 2, 3)],
        )
        with override_settings(SERVICE_NAME="notifications"):
            # The consumer has its own database and starts with no checkpoint.
            other = uuid4()
            for sequence, name in enumerate(("SigningRequested", "ContractSigned"), 1):
                message = event(sequence + 1, other, name)
                accept(message, encode(message), sequence, None)
        self.assertEqual(Inbox.objects.count(), 2)

    def test_reject_wrong_version_aggregate_and_cause(self):
        message = event()
        with transaction.atomic():
            for changes in (
                {"schemaVersion": 2},
                {"aggregateId": str(uuid4())},
                {"sourceService": "finance"},
                {"payload": {}},
                {"causationId": str(uuid4())},
            ):
                with self.assertRaises(ValueError):
                    publish(message | changes)
            with self.assertRaises(ValueError):
                publish(message, parent=event())
        self.assertFalse(Outbox.objects.exists())

    def test_same_revision_cannot_be_published_twice(self):
        aggregate = uuid4()

        def operation():
            with transaction.atomic():
                try:
                    publish(event(1, aggregate))
                except IntegrityError:
                    return False
                return True

        self.assertCountEqual(parallel(operation), [True, False])
        self.assertEqual(Delivery.objects.count(), 2)

    @override_settings(SERVICE_NAME="finance")
    def test_gap_conflicts_and_atomic_effects(self):
        first = event()
        second = event(2, first["aggregateId"])

        def effect(message):
            Job.objects.create(kind="effect", key=message["eventId"], payload={})

        def fail(message):
            effect(message)
            raise RuntimeError

        with self.assertRaises(Conflict):
            accept(second, encode(second), 2, effect)
        with self.assertRaises(RuntimeError):
            accept(first, encode(first), 1, fail)
        self.assertFalse(Job.objects.exists())
        self.assertFalse(Inbox.objects.exists())
        self.assertTrue(accept(first, encode(first), 1, effect))
        self.assertFalse(accept(first, encode(first), 1, effect))
        for message, sequence in [
            (first, 2),
            (second, 1),
            (first | {"correlationId": str(uuid4())}, 1),
        ]:
            with self.assertRaises(Conflict):
                accept(message, encode(message), sequence, effect)
        self.assertTrue(accept(second, encode(second), 2, effect))
        self.assertEqual(Job.objects.count(), 2)

    @override_settings(SERVICE_NAME="finance")
    def test_concurrent_inbox(self):
        message = event()

        def operation():
            return accept(
                message,
                encode(message),
                1,
                lambda _: Job.objects.create(kind="effect", key="only", payload={}),
            )

        self.assertCountEqual(parallel(operation), [True, False])
        self.assertEqual(Job.objects.count(), 1)

    def test_concurrent_event_id_conflict_between_streams(self):
        key = Ed25519PrivateKey.generate()
        event_id = str(uuid4())
        before_insert = Barrier(2, timeout=10)

        def synchronize(stream, revision):
            advance(stream, revision)
            before_insert.wait()

        def effect(message):
            Job.objects.create(kind="effect", key=message["aggregateId"], payload={})

        requests = []
        for _ in range(2):
            message = event() | {"eventId": event_id}
            raw = encode(message)
            token = issue_delivery(
                key, "finance", event_id, message["eventType"], 1, raw
            )
            request = RequestFactory().post(
                "/internal/v1/events/",
                raw,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {token}",
                HTTP_X_DELIVERY_SEQUENCE="1",
            )
            requests.append(request)

        def send():
            return receive(requests.pop()).status_code

        with (
            override_settings(
                SERVICE_NAME="finance",
                SERVICE_PASS_PUBLIC_KEYS={"tenancy": key.public_key()},
                EVENT_HANDLERS={"TenantUpdated": effect},
            ),
            patch("service_passes.delivery.events.advance", synchronize),
        ):
            self.assertCountEqual(parallel(send), [200, 409])
        self.assertEqual(Inbox.objects.count(), 1)
        self.assertEqual(Stream.objects.count(), 1)
        self.assertEqual(Stream.objects.get().sequence, 1)
        self.assertEqual(Job.objects.count(), 1)

    def test_signed_delivery_and_fresh_retries(self):
        key = Ed25519PrivateKey.generate()
        message = event()
        raw = encode(message)

        def token():
            return issue_delivery(
                key, "finance", message["eventId"], message["eventType"], 1, raw
            )

        def send(pass_token, data=raw, seq="1"):
            request = RequestFactory().post(
                "/internal/v1/events/",
                data,
                content_type="application/json",
                HTTP_AUTHORIZATION=f"Bearer {pass_token}",
                HTTP_X_DELIVERY_SEQUENCE=seq,
            )
            with override_settings(
                SERVICE_NAME="finance",
                SERVICE_PASS_PUBLIC_KEYS={"tenancy": key.public_key()},
            ):
                return receive(request).status_code

        self.assertEqual(send(token(), raw + b" "), 403)
        self.assertEqual(send(token(), seq="2"), 403)
        self.assertEqual(send(issue(key, "finance", message["eventId"])), 401)
        original = token()
        self.assertEqual(send(original), 200)
        self.assertEqual(send(original), 401)
        self.assertEqual(send(token()), 200)
        self.assertEqual(Inbox.objects.count(), 1)

    def test_wrong_publisher_and_consumer_are_denied(self):
        message = event()
        raw = encode(message)
        key = Ed25519PrivateKey.generate()
        with override_settings(SERVICE_NAME="identity"):
            forged = issue_delivery(
                key, "finance", message["eventId"], message["eventType"], 1, raw
            )
        request = RequestFactory().post(
            "/internal/v1/events/",
            raw,
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {forged}",
            HTTP_X_DELIVERY_SEQUENCE="1",
        )
        with override_settings(
            SERVICE_NAME="finance",
            SERVICE_PASS_PUBLIC_KEYS={"identity": key.public_key()},
        ):
            self.assertEqual(receive(request).status_code, 403)
        with override_settings(SERVICE_NAME="identity"), self.assertRaises(ValueError):
            accept(message, raw, 1, None)
        self.assertFalse(Inbox.objects.exists())

    def test_idempotent_result_and_fingerprint(self):
        actor = uuid4()

        def apply():
            return Job.objects.create(kind="effect", key="change", payload={}).pk

        def operation():
            return once(actor, "change", "key", {"value": 1}, apply)

        results = parallel(operation)
        self.assertEqual(results[0], results[1])
        self.assertEqual(Job.objects.count(), 1)
        with self.assertRaises(Conflict):
            once(actor, "change", "key", {"value": 2}, apply)
        with self.assertRaises(RuntimeError):
            once(actor, "change", "next", {}, lambda: publish(event()) and fail())
        self.assertEqual(RequestKey.objects.count(), 1)
        self.assertFalse(Outbox.objects.exists())


def fail():
    raise RuntimeError("fictional confidential text")


@override_settings(JOB_HANDLERS={"local": lambda payload: fail()})
class WorkerTests(TransactionTestCase):
    def test_concurrent_claim_and_expired_lease(self):
        job = enqueue("local", "key", {})
        self.assertEqual(job.pk, enqueue("local", "key", {}).pk)
        with self.assertRaises(Conflict):
            enqueue("local", "key", {"changed": True})
        owners = [row for row in parallel(lambda: claim("local")) if row]
        self.assertEqual(len(owners), 1)
        Job.objects.update(lease_until=timezone.now() - timedelta(seconds=1))
        new = claim("local")
        with self.assertRaises(Job.DoesNotExist):
            run_local(owners[0], lambda _: fail())
        run_local(new, lambda _: None)
        job.refresh_from_db()
        self.assertEqual((job.status, job.attempts), ("done", 2))

    def test_last_lease_expiry_and_controlled_retry(self):
        job = enqueue("local", "key", {})
        job.attempts = 4
        job.save()
        claim("local")
        Job.objects.update(lease_until=timezone.now() - timedelta(seconds=1))
        self.assertIsNone(claim("local"))
        job.refresh_from_db()
        self.assertEqual((job.status, job.last_error), ("failed", "LEASE_EXPIRED"))
        actor = uuid4()
        with override_settings(RETRY_LANDLORD_ID=str(actor)):
            with self.assertRaises(CommandError):
                call_command(
                    "run_jobs", "local", "--retry", str(job.pk), "--actor", str(uuid4())
                )
            call_command(
                "run_jobs", "local", "--retry", str(job.pk), "--actor", str(actor)
            )
            with self.assertRaises(CommandError):
                call_command(
                    "run_jobs", "local", "--retry", str(job.pk), "--actor", str(actor)
                )
        self.assertEqual(Retry.objects.get().actor, actor)

    def test_bounded_retry_audit_and_safe_errors(self):
        job = enqueue("local", "key", {})
        for _ in range(5):
            self.assertTrue(run_one("local"))
            self.assertFalse(run_one("local"))
            Job.objects.update(due=timezone.now())
        job.refresh_from_db()
        self.assertEqual((job.status, job.last_error), ("failed", "JOB_FAILED"))
        actor = uuid4()
        with self.assertRaises(PermissionError):
            retry_failed(job.pk, actor, kind="local")
        with override_settings(RETRY_LANDLORD_ID=str(actor)):
            retry_failed(job.pk, actor, kind="local")
        self.assertEqual(Retry.objects.get().attempts, 5)
        with override_settings(JOB_HANDLERS={"local": lambda _: None}):
            run_one("local")
        job.refresh_from_db()
        self.assertEqual(job.status, "done")

    @override_settings(SERVICE_NAME="tenancy")
    def test_failed_delivery_blocks_only_its_own_stream(self):
        first = event()
        with transaction.atomic():
            publish(first)
            publish(event(2, first["aggregateId"]))
        failed = Delivery.objects.get(sequence=1, stream__consumer="finance").job
        failed.status = "failed"
        failed.save()
        with patch("service_passes.delivery.transport.send") as send:
            self.assertTrue(run_one("delivery"))
            self.assertTrue(run_one("delivery"))
            self.assertFalse(run_one("delivery"))
        self.assertEqual(
            [call.args[0].stream.consumer for call in send.call_args_list],
            ["notifications", "notifications"],
        )
        actor = uuid4()
        with override_settings(RETRY_LANDLORD_ID=str(actor)):
            retry_failed(failed.pk, actor, kind="delivery")
        self.assertTrue(claim("delivery"))
