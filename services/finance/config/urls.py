from django.http import JsonResponse
from django.urls import path
from service_passes.delivery.monitoring import private_status, ready
from service_passes.delivery.views import receive
from service_passes.views import internal_liveness


def liveness(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/live/", liveness),
    path("health/ready/", ready),
    path("internal/v1/jobs/<uuid:job_id>", private_status),
    path("internal/v1/health/live/", internal_liveness),
    path("internal/v1/events/", receive),
]
