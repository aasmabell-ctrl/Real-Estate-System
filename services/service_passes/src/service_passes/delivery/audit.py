import json
import logging
from uuid import UUID, uuid4

from django.conf import settings
from django.db import transaction

from .models import Audit

logger = logging.getLogger("dasso.audit")
ACTIONS = {
    "auth",
    "job.read",
    "job.run",
    "job.retry",
    "event.publish",
    "event.receive",
    "request",
}
OUTCOMES = {"ok", "denied", "failed", "duplicate", "pending"}


def record(action, correlation, outcome, *, actor=None, entity=None, service=None):
    if action not in ACTIONS or outcome not in OUTCOMES:
        raise ValueError("Invalid audit category")
    if service and service not in {"identity", "tenancy", "finance", "notifications"}:
        raise ValueError("Invalid service")
    correlation = UUID(str(correlation))
    Audit.objects.create(
        action=action,
        outcome=outcome,
        correlation_id=correlation,
        actor_type=service or ("landlord" if actor else "system"),
        actor_reference=actor,
        entity_reference=entity,
    )
    # Never serialize request data, exception text, actor or resource identifiers.
    line = json.dumps(
        {
            "service": settings.SERVICE_NAME,
            "action": action,
            "outcome": outcome,
            "correlationId": str(correlation),
        }
    )
    transaction.on_commit(lambda: logger.info(line))


class Correlation:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request.correlation = uuid4()
        response = self.get_response(request)
        response["X-Correlation-ID"] = str(request.correlation)
        if request.path.startswith("/api/v1/auth/"):
            user = getattr(request, "user", None)
            record(
                "auth",
                request.correlation,
                "ok" if response.status_code < 400 else "denied",
                actor=user.pk if user and user.is_authenticated else None,
            )
        return response
