import json
from uuid import UUID

from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from service_passes.credentials import ForbiddenPass, InvalidPass, consume_delivery

from .events import Conflict, accept


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


@never_cache
@csrf_exempt
@require_POST
def receive(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    if scheme.lower() != "bearer":
        return JsonResponse({"code": "AUTHENTICATION_REQUIRED"}, status=401)
    if request.content_type != "application/json":
        return JsonResponse({"code": "INVALID_EVENT"}, status=400)
    raw = request.read(32769)
    if len(raw) > 32768:
        return JsonResponse({"code": "INVALID_EVENT"}, status=413)
    try:
        message = json.loads(raw.decode(), object_pairs_hook=unique_fields)
        sequence = int(request.headers["X-Delivery-Sequence"])
        if not 0 < sequence <= 2**63 - 1:
            raise ValueError
        event_id = UUID(message["eventId"])
        issuer = consume_delivery(token, event_id, message["eventType"], sequence, raw)
        if issuer != message["sourceService"]:
            raise ForbiddenPass
        # T07 commits the inbox itself. Later domain handlers run in this transaction.
        handlers = getattr(settings, "EVENT_HANDLERS", {})
        accept(message, raw, sequence, handlers.get(message["eventType"]))
        request.correlation = UUID(message["correlationId"])
    except InvalidPass:
        return JsonResponse({"code": "AUTHENTICATION_REQUIRED"}, status=401)
    except ForbiddenPass:
        return JsonResponse({"code": "ACCESS_DENIED"}, status=403)
    except Conflict:
        return JsonResponse({"code": "DELIVERY_CONFLICT"}, status=409)
    except (KeyError, TypeError, ValueError, AttributeError, RecursionError):
        return JsonResponse({"code": "INVALID_EVENT"}, status=400)
    return JsonResponse(
        {"status": "accepted", "eventId": str(event_id), "sequence": sequence}
    )
