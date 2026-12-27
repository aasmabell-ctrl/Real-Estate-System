from uuid import UUID

from django.http import JsonResponse
from django.views.decorators.cache import never_cache
from django.views.decorators.http import require_GET

from .credentials import ForbiddenPass, InvalidPass, consume


@never_cache
@require_GET
def internal_liveness(request):
    scheme, _, token = request.headers.get("Authorization", "").partition(" ")
    try:
        if scheme.lower() != "bearer":
            raise InvalidPass
        request_id = UUID(request.headers.get("X-Request-ID", ""))
        consume(token, request_id)
    except (InvalidPass, ValueError):
        return JsonResponse({"code": "AUTHENTICATION_REQUIRED"}, status=401)
    except ForbiddenPass:
        return JsonResponse({"code": "ACCESS_DENIED"}, status=403)
    return JsonResponse({"status": "ok"})
