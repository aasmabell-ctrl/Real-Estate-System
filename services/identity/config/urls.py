from django.http import JsonResponse
from django.urls import path


def liveness(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [path("health/live/", liveness)]
