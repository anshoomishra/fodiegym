import os

from django.core.exceptions import ImproperlyConfigured

from .base import *


DEBUG = True
ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
STORAGES = {
    **STORAGES,
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

if not os.environ.get("DB_HOST"):
    raise ImproperlyConfigured(
        "DB_HOST is required for local PostGIS development; use Docker Compose."
    )

DATABASES = {
    "default": {
        "ENGINE": "django.contrib.gis.db.backends.postgis",
        "NAME": os.environ.get("DB_NAME", ""),
        "USER": os.environ.get("DB_USER", ""),
        "PASSWORD": os.environ.get("DB_PASSWORD", ""),
        "HOST": os.environ["DB_HOST"],
        "PORT": os.environ.get("DB_PORT", "5432"),
    }
}
