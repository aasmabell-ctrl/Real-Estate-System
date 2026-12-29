from allauth.headless.account import views as account
from allauth.headless.constants import Client
from allauth.headless.mfa import views as mfa
from django.http import JsonResponse
from django.urls import path
from django.views.decorators.cache import never_cache
from django.views.decorators.csrf import ensure_csrf_cookie
from service_passes.delivery.monitoring import poll, ready
from service_passes.views import internal_liveness

from accounts.recovery import CompleteReset, RequestReset


def liveness(request):
    return JsonResponse({"status": "ok"})


urlpatterns = [
    path("health/live/", liveness),
    path("health/ready/", ready),
    path("api/v1/jobs/<str:service>/<uuid:job_id>", poll),
    path("internal/v1/health/live/", internal_liveness),
]

for route, view in (
    ("login", account.LoginView),
    ("session", account.SessionView),
    ("password/request", RequestReset),
    ("password/reset", CompleteReset),
    ("2fa/authenticate", mfa.AuthenticateView),
):
    endpoint = view.as_api_view(client=Client.BROWSER)
    if route == "session":
        endpoint = ensure_csrf_cookie(endpoint)
    urlpatterns.append(path(f"api/v1/auth/{route}", never_cache(endpoint)))
