"""Django settings for the fuel route API."""

import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"

SECRET_KEY = os.environ.get("DJANGO_SECRET_KEY", "dev-only-insecure-key-change-me")
DEBUG = os.environ.get("DJANGO_DEBUG", "1") == "1"
ALLOWED_HOSTS = os.environ.get("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",")

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.staticfiles",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": BASE_DIR / "db.sqlite3",
    }
}

CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
        "LOCATION": "fuel-route",
        "TIMEOUT": 60 * 60 * 24,
    }
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# --- Trip planning ---------------------------------------------------------
FUEL_ROUTE = {
    # Vehicle
    "MAX_RANGE_MILES": 500.0,
    "MILES_PER_GALLON": 10.0,
    # A station counts as "on the route" if it is within this many miles of it.
    "CORRIDOR_MILES": float(os.environ.get("CORRIDOR_MILES", "5")),
    # Only stop early for fuel that is at least this much cheaper (USD/gal).
    # 0 gives the exact optimum, which can include tiny "top-up" stops.
    "PRICE_TOLERANCE": float(os.environ.get("PRICE_TOLERANCE", "0.05")),
    # With start_fuel=empty the truck still has this much reserve to reach a pump.
    "EMPTY_TANK_RESERVE_MILES": 25.0,
    # External services (both free, no API key).
    "OSRM_URL": os.environ.get("OSRM_URL", "https://router.project-osrm.org"),
    "NOMINATIM_URL": os.environ.get("NOMINATIM_URL", "https://nominatim.openstreetmap.org"),
    "HTTP_USER_AGENT": os.environ.get("HTTP_USER_AGENT", "fuel-route-api/1.0 (assessment project)"),
    "HTTP_TIMEOUT": 15,
    # Max points kept in the returned route geometry (keeps responses light).
    "MAX_RESPONSE_POINTS": 1500,
}
