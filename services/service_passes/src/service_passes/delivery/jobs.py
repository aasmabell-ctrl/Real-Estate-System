from datetime import timedelta
from uuid import uuid4

from django.conf import settings
from django.db import transaction
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from .audit import record
from .events import Conflict, encode
from .models import Delivery, Job, Retry

MAX_ATTEMPTS = 5
LEASE = timedelta(seconds=60)
PUBLISHERS = {"finance", "tenancy"}


def enqueue(kind, key, payload):
    if kind == "delivery" or kind not in getattr(settings, "JOB_HANDLERS", {}):
        raise ValueError("Unknown local job")
    job, _ = Job.objects.get_or_create(
        kind=kind, key=key, defaults={"payload": payload}
    )
    if encode(job.payload) != encode(payload):
        raise Conflict("Job contents changed")
    return job


@transaction.atomic
def claim(kind):
    now = timezone.now()
    candidates = Job.objects.select_for_update(skip_locked=True).filter(kind=kind)
    if kind == "delivery":
        earlier = Delivery.objects.filter(
            stream_id=OuterRef("delivery__stream_id"),
            sequence__lt=OuterRef("delivery__sequence"),
        ).exclude(job__status="done")
        candidates = candidates.filter(
            delivery__stream__publisher=settings.SERVICE_NAME
        ).filter(~Exists(earlier))
    job = (
        candidates.filter(
            Q(status="pending", due__lte=now)
            | Q(status="running", lease_until__lte=now)
        )
        .order_by("due", "id")
        .first()
    )
    if job is None:
        return None
    if job.attempts >= MAX_ATTEMPTS:
        finish(job, "LEASE_EXPIRED")
        return None
    job.status = "running"
    job.attempts += 1
    job.lease_id = uuid4()
    job.lease_until = now + LEASE
    job.save()
    return job


def finish(job, error=""):
    job.lease_id = None
    job.lease_until = None
    job.last_error = error
    if not error:
        job.status = "done"
        job.completed_at = timezone.now()
    elif job.attempts >= MAX_ATTEMPTS:
        job.status = "failed"
    else:
        job.status = "pending"
        job.due = timezone.now() + timedelta(seconds=2**job.attempts)
    job.save()
    record("job.run", uuid4(), "failed" if error else "ok", entity=job.pk)


def current(claimed):
    return Job.objects.select_for_update().get(
        pk=claimed.pk,
        status="running",
        lease_id=claimed.lease_id,
        lease_until__gt=timezone.now(),
    )


@transaction.atomic
def run_local(claimed, handler):
    job = current(claimed)
    handler(job.payload)
    finish(job)


def run_one(kind):
    if kind == "delivery":
        if settings.SERVICE_NAME not in PUBLISHERS:
            raise ValueError("Not a publisher")
        from .transport import send
    else:
        handler = getattr(settings, "JOB_HANDLERS", {}).get(kind)
        if handler is None:
            raise ValueError("Unknown local job")
    job = claim(kind)
    if job is None:
        return False
    try:
        if kind == "delivery":
            send(job.delivery)
            with transaction.atomic():
                finish(current(job))
        else:
            run_local(job, handler)
    except Exception:
        # Never persist provider messages, credentials or event data in errors.
        with transaction.atomic():
            try:
                finish(
                    current(job),
                    "DELIVERY_FAILED" if kind == "delivery" else "JOB_FAILED",
                )
            except Job.DoesNotExist:
                # A stale worker must never overwrite the new owner’s result.
                pass
    return True


@transaction.atomic
def retry_failed(job_id, actor, *, kind):
    if actor is None or str(actor) != getattr(settings, "RETRY_LANDLORD_ID", None):
        raise PermissionError("Retry denied")
    job = Job.objects.select_for_update().get(pk=job_id, status="failed", kind=kind)
    if job.kind == "delivery":
        delivery = job.delivery
        if delivery.stream.publisher != settings.SERVICE_NAME:
            raise PermissionError("Wrong publisher")
        if (
            delivery.stream.delivery_set.filter(sequence__lte=delivery.sequence).count()
            != delivery.sequence
        ):
            raise Conflict("Incomplete delivery history")
    elif job.kind not in getattr(settings, "JOB_HANDLERS", {}):
        raise PermissionError("Unknown local job")
    Retry.objects.create(
        job=job, actor=actor, attempts=job.attempts, last_error=job.last_error
    )
    record("job.retry", uuid4(), "ok", actor=actor, entity=job.pk)
    job.attempts = 0
    job.status = "pending"
    job.due = timezone.now()
    job.save()
