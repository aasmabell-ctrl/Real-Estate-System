"""Development-only settings for the notifications service."""

import json
import os
from pathlib import Path

from django.core.management.utils import get_random_secret_key


def read_secret(name, fallback=""):
    secret_file = os.environ.get(f"{name}_FILE")
    if secret_file:
        return Path(secret_file).read_text(encoding="utf-8").strip()
    return os.environ.get(name, fallback)


SECRET_KEY = read_secret("DJANGO_SECRET_KEY") or get_random_secret_key()
DEBUG = False
ALLOWED_HOSTS = ["localhost", "127.0.0.1", "testserver", "notifications"]
INSTALLED_APPS = [
    "service_passes",
    "service_passes.delivery",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "rest_framework",
]
MIDDLEWARE = [
    "service_passes.delivery.audit.Correlation",
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]
ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
if os.environ.get("DB_HOST"):
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.environ["DB_NAME"],
            "USER": os.environ["DB_USER"],
            "PASSWORD": read_secret("DB_PASSWORD"),
            "HOST": os.environ["DB_HOST"],
            "PORT": os.environ.get("DB_PORT", "5432"),
        }
    }
else:
    DATABASES = {"default": {"ENGINE": "django.db.backends.dummy"}}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
SERVICE_NAME = "notifications"
SERVICE_PASS_PUBLIC_KEYS = json.loads(read_secret("SERVICE_PASS_PUBLIC_KEYS", "{}"))

EVENT_SCHEMAS = Path(__file__).resolve().parents[3] / "contracts/events/v1"
RETRY_LANDLORD_ID = read_secret("RETRY_LANDLORD_ID")

# Request paths, headers and exception details can contain credentials.
LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {
        "discard": {"class": "logging.NullHandler"},
        "structured": {"class": "logging.StreamHandler", "formatter": "json"},
    },
    "formatters": {"json": {"format": "%(message)s"}},
    "loggers": {
        "django": {"handlers": ["discard"], "propagate": False},
        "django.server": {"handlers": ["discard"], "propagate": False},
        "dasso.audit": {
            "handlers": ["structured"],
            "level": "INFO",
            "propagate": False,
        },
    },
}
