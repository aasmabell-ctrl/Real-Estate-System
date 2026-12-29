import json
from hashlib import sha256
from uuid import UUID

from django.conf import settings
from django.db import transaction

from .audit import record as audit
from .catalogue import validate
from .models import Delivery, Inbox, Job, Outbox, RequestKey, Stream


class Conflict(Exception):
    pass


def encode(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"), allow_nan=False
    ).encode()


@transaction.atomic
def once(requester, operation, key, body, apply):
    """Commit a UUID result and the local operation together."""
    if not key or not operation:
        raise ValueError("Missing idempotency scope")
    digest = sha256(encode(body)).hexdigest()
    record, created = RequestKey.objects.select_for_update().get_or_create(
        requester=requester,
        operation=operation,
        key=key,
        defaults={"fingerprint": digest},
    )
    if record.fingerprint != digest:
        raise Conflict("Request contents changed")
    if created:
        record.result = UUID(str(apply()))
        record.save(update_fields=["result"])
    return record.result


def stream_for(message, kind, consumer):
    stream, _ = Stream.objects.select_for_update().get_or_create(
        publisher=message["sourceService"],
        consumer=consumer,
        aggregate_type=kind,
        aggregate_id=message["aggregateId"],
    )
    return stream


def advance(stream, revision):
    if revision <= stream.revision:
        raise Conflict("Stale revision")
    stream.revision = revision
    stream.sequence += 1
    stream.save(update_fields=["sequence", "revision"])


def publish(message, *, parent=None):
    """Call inside the publisher's transaction after its local write."""
    if not transaction.get_connection().in_atomic_block:
        raise RuntimeError("Publication requires an active transaction")
    return _publish(message, parent)


@transaction.atomic
def _publish(message, parent):
    kind, targets = validate(message)
    if message["sourceService"] != settings.SERVICE_NAME:
        raise ValueError("Wrong publisher")
    if parent is None:
        if "causationId" in message:
            raise ValueError("Missing parent")
    elif (
        message.get("causationId") != parent["eventId"]
        or message["correlationId"] != parent["correlationId"]
    ):
        raise ValueError("Invalid cause")
    revision = message["aggregateVersion"]
    raw = encode(message)
    event = Outbox.objects.create(
        id=message["eventId"],
        message=raw,
        digest=sha256(raw).hexdigest(),
        aggregate_type=kind,
        aggregate_id=message["aggregateId"],
        revision=revision,
    )
    for target in targets:
        stream = stream_for(message, kind, target)
        advance(stream, revision)
        job = Job.objects.create(
            kind="delivery", key=f"{event.pk}:{target}", payload={}
        )
        Delivery.objects.create(
            job=job, event=event, stream=stream, sequence=stream.sequence
        )
    audit("event.publish", message["correlationId"], "ok", entity=event.pk)
    return event


@transaction.atomic
def accept(message, raw, sequence, apply):
    kind, targets = validate(message)
    consumer = settings.SERVICE_NAME
    if consumer not in targets:
        raise ValueError("Wrong consumer")
    stream = stream_for(message, kind, consumer)
    digest = sha256(raw).hexdigest()
    existing = Inbox.objects.filter(
        publisher=stream.publisher, event_id=message["eventId"]
    ).first()
    if existing:
        if (existing.stream_id, existing.sequence, existing.digest) != (
            stream.pk,
            sequence,
            digest,
        ):
            raise Conflict("Event identity conflict")
        audit(
            "event.receive",
            message["correlationId"],
            "duplicate",
            service=stream.publisher,
            entity=existing.event_id,
        )
        return False
    if sequence != stream.sequence + 1:
        raise Conflict("Delivery sequence gap or conflict")
    advance(stream, message["aggregateVersion"])
    # Different streams take different locks. The publisher/event constraint
    # arbitrates concurrent reuse across them. Roll back the losing checkpoint.
    _, created = Inbox.objects.get_or_create(
        publisher=stream.publisher,
        event_id=message["eventId"],
        defaults={
            "stream": stream,
            "sequence": sequence,
            "digest": digest,
            "message": raw,
        },
    )
    if not created:
        raise Conflict("Event identity conflict")
    if apply is not None:
        apply(message)
    audit(
        "event.receive",
        message["correlationId"],
        "ok",
        service=stream.publisher,
        entity=message["eventId"],
    )
    return True
