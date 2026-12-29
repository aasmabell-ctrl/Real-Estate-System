import json
import os
from pathlib import Path
from urllib.request import ProxyHandler, Request, build_opener

from cryptography.hazmat.primitives.serialization import load_pem_private_key
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from service_passes.credentials import (
    SERVICES,
    ForbiddenPass,
    InvalidPass,
    _consume,
    _issue,
)
from service_passes.models import ConsumedPass

from .audit import record
from .models import Audit, Job
from .transport import NoRedirect

STATES = {"pending", "running", "done", "failed"}


@never_cache
@require_GET
def ready(request):
    try:
        for model in (Job, Audit, ConsumedPass):
            model.objects.exists()
    except Exception:
        return JsonResponse({"status": "unavailable"}, status=503)
    return JsonResponse({"status": "ok"})


def status(job_id):
    value = Job.objects.filter(pk=job_id).values_list("status", flat=True).first()
    if value is not None and value not in STATES:
        raise ValueError("Invalid status")
    return value


def result(service, job_id, value):
    if value is None:
        return JsonResponse({"code": "NOT_FOUND"}, status=404)
    return JsonResponse({"service": service, "jobId": str(job_id), "status": value})


def remote(service, job_id, correlation):
    key = load_pem_private_key(
        Path(os.environ["SERVICE_PASS_PRIVATE_KEY_FILE"]).read_bytes(), None
    )
    token = _issue(key, service, correlation, "jobs.read", {"job": str(job_id)})
    request = Request(
        f"http://{service}:8000/internal/v1/jobs/{job_id}",
        headers={"Authorization": f"Bearer {token}", "X-Request-ID": str(correlation)},
    )
    with build_opener(ProxyHandler({}), NoRedirect()).open(
        request, timeout=5
    ) as response:
        data = json.loads(response.read(512))
        if data.get("correlationId") != str(correlation) or data.get(
            "status"
        ) not in STATES | {None}:
            raise ValueError("Invalid response")
        return data["status"]


@never_cache
@require_GET
def poll(request, service, job_id):
    user = request.user
    if not user.is_authenticated:
        return JsonResponse({"code": "AUTHENTICATION_REQUIRED"}, status=401)
    if not user.is_active or not user.has_perm("delivery.view_job"):
        return JsonResponse({"code": "ACCESS_DENIED"}, status=403)
    if service not in SERVICES:
        return JsonResponse({"code": "NOT_FOUND"}, status=404)
    try:
        value = (
            status(job_id)
            if service == settings.SERVICE_NAME
            else remote(service, job_id, request.correlation)
        )
    except Exception:
        record("job.read", request.correlation, "failed", actor=user.pk, entity=job_id)
        return JsonResponse({"code": "UNAVAILABLE"}, status=503)
    record(
        "job.read",
        request.correlation,
        "ok" if value else "denied",
        actor=user.pk,
        entity=job_id,
    )
    return result(service, job_id, value)


@never_cache
@require_GET
def private_status(request, job_id):
    from uuid import UUID

    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    try:
        if scheme.lower() != "bearer":
            raise InvalidPass
        correlation = UUID(request.headers["X-Request-ID"])
        issuer = _consume(token, correlation, "jobs.read", {"job": str(job_id)})
        if issuer != "identity":
            raise ForbiddenPass
    except (KeyError, ValueError, InvalidPass):
        return JsonResponse({"code": "AUTHENTICATION_REQUIRED"}, status=401)
    except ForbiddenPass:
        return JsonResponse({"code": "ACCESS_DENIED"}, status=403)
    request.correlation = correlation
    value = status(job_id)
    record(
        "job.read",
        correlation,
        "ok" if value else "denied",
        service=issuer,
        entity=job_id,
    )
    return JsonResponse({"correlationId": str(correlation), "status": value})
