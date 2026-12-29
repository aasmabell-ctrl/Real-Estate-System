from uuid import uuid4

from django.db import models
from django.utils import timezone


class Record(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid4, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        abstract = True


class Stream(Record):
    publisher = models.CharField(max_length=32)
    consumer = models.CharField(max_length=32)
    aggregate_type = models.CharField(max_length=64)
    aggregate_id = models.UUIDField()
    sequence = models.PositiveBigIntegerField(default=0)
    revision = models.PositiveBigIntegerField(default=0)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["publisher", "consumer", "aggregate_type", "aggregate_id"],
                name="unique_delivery_stream",
            )
        ]


class Outbox(Record):
    message = models.BinaryField()
    digest = models.CharField(max_length=64)
    aggregate_type = models.CharField(max_length=64)
    aggregate_id = models.UUIDField()
    revision = models.PositiveBigIntegerField()

    class Meta:
        db_table = "outbox_events"
        constraints = [
            models.UniqueConstraint(
                fields=["aggregate_type", "aggregate_id", "revision"],
                name="unique_outbox_revision",
            )
        ]


class Job(Record):
    kind = models.CharField(max_length=64)
    key = models.CharField(max_length=255)
    payload = models.JSONField()
    status = models.CharField(max_length=16, default="pending")
    attempts = models.PositiveIntegerField(default=0)
    due = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True)
    lease_id = models.UUIDField(null=True)
    completed_at = models.DateTimeField(null=True)
    last_error = models.CharField(max_length=64, blank=True)

    class Meta:
        db_table = "background_jobs"
        constraints = [
            models.UniqueConstraint(fields=["kind", "key"], name="unique_logical_job")
        ]
        indexes = [
            models.Index(fields=["kind", "status", "due"]),
            models.Index(fields=["kind", "status", "lease_until"]),
        ]


class Delivery(Record):
    job = models.OneToOneField(Job, on_delete=models.PROTECT)
    event = models.ForeignKey(Outbox, on_delete=models.PROTECT)
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT)
    sequence = models.PositiveBigIntegerField()

    class Meta:
        db_table = "outbox_deliveries"
        constraints = [
            models.UniqueConstraint(
                fields=["event", "stream"], name="unique_event_target"
            ),
            models.UniqueConstraint(
                fields=["stream", "sequence"], name="unique_delivery_sequence"
            ),
        ]


class Inbox(Record):
    publisher = models.CharField(max_length=32)
    event_id = models.UUIDField()
    stream = models.ForeignKey(Stream, on_delete=models.PROTECT)
    sequence = models.PositiveBigIntegerField()
    digest = models.CharField(max_length=64)
    message = models.BinaryField()

    class Meta:
        db_table = "inbox_events"
        constraints = [
            models.UniqueConstraint(
                fields=["publisher", "event_id"], name="unique_inbox_event"
            ),
            models.UniqueConstraint(
                fields=["stream", "sequence"], name="unique_inbox_sequence"
            ),
        ]


class RequestKey(Record):
    requester = models.UUIDField()
    operation = models.CharField(max_length=64)
    key = models.CharField(max_length=255)
    fingerprint = models.CharField(max_length=64)
    result = models.UUIDField(null=True)

    class Meta:
        db_table = "idempotency_keys"
        constraints = [
            models.UniqueConstraint(
                fields=["requester", "operation", "key"], name="unique_request_key"
            )
        ]


class Retry(Record):
    job = models.ForeignKey(Job, on_delete=models.PROTECT)
    actor = models.UUIDField()
    attempts = models.PositiveIntegerField()
    last_error = models.CharField(max_length=64)


class Audit(Record):
    action = models.CharField(max_length=32)
    correlation_id = models.UUIDField(db_index=True)
    actor_type = models.CharField(max_length=32)
    actor_reference = models.UUIDField(null=True)
    entity_reference = models.UUIDField(null=True)
    outcome = models.CharField(max_length=16)

    class Meta:
        db_table = "audit_logs"
        default_permissions = ()
