"""Django settings for the Weather-Aware Truck Routing API.

Everything environment-specific comes from environment variables (or a
repo-root `.env` file in local development). See `.env.example`.
"""

import re
from pathlib import Path

import environ
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_ROOT = BASE_DIR.parent

env = environ.Env(
    DJANGO_DEBUG=(bool, False),
    DJANGO_ALLOWED_HOSTS=(list, ["localhost", "127.0.0.1"]),
    DJANGO_CSRF_TRUSTED_ORIGINS=(list, []),
    TOMTOM_API_KEY=(str, ""),
    REDIS_URL=(str, ""),
    API_RATE_GEOCODE=(str, "60/min"),
    API_RATE_PLAN=(str, "10/min"),
    DJANGO_NUM_PROXIES=(int, None),
    WEATHER_SCENARIO=(str, ""),
)
if (REPO_ROOT / ".env").exists():
    environ.Env.read_env(REPO_ROOT / ".env")

DEBUG = env("DJANGO_DEBUG")
SECRET_KEY = env("DJANGO_SECRET_KEY", default="")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("DJANGO_SECRET_KEY must be set when DJANGO_DEBUG is false.")
    SECRET_KEY = "django-insecure-local-development-only"

ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS")
# Render sets the service's public host name, and its health checks use it too.
if render_host := env.str("RENDER_EXTERNAL_HOSTNAME", default=""):
    ALLOWED_HOSTS.append(render_host)
CSRF_TRUSTED_ORIGINS = env("DJANGO_CSRF_TRUSTED_ORIGINS")

# Third-party API keys
TOMTOM_API_KEY = env("TOMTOM_API_KEY")

# Demo only: "winter_storm" replaces the real forecast with a synthetic storm
# (trips/providers/scenario.py). Empty means real Open-Meteo forecasts.
WEATHER_SCENARIOS = ("", "winter_storm")
WEATHER_SCENARIO = env("WEATHER_SCENARIO")
if WEATHER_SCENARIO not in WEATHER_SCENARIOS:
    raise ImproperlyConfigured(f"WEATHER_SCENARIO must be one of {WEATHER_SCENARIOS}.")

# Weather forecasts are cached per location (see trips/providers/openmeteo.py).
# Redis when REDIS_URL is set (shared by all workers), else per-process memory.
REDIS_URL = env("REDIS_URL")
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.redis.RedisCache",
            "LOCATION": REDIS_URL,
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "weather",
            "OPTIONS": {"MAX_ENTRIES": 5000},
        }
    }

# The API is stateless JSON: no sessions, auth, admin or database models.
INSTALLED_APPS = [
    "django.contrib.staticfiles",
    "rest_framework",
    "trips",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.middleware.gzip.GZipMiddleware",
    "django.middleware.common.CommonMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"
DATABASES: dict = {}
TEMPLATES: list = []

REST_FRAMEWORK = {
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PARSER_CLASSES": ["rest_framework.parsers.JSONParser"],
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "UNAUTHENTICATED_USER": None,
    # Per-client limits that protect the free TomTom and Open-Meteo quotas. Counts live
    # in the default cache, so they are shared between workers only with Redis.
    "DEFAULT_THROTTLE_RATES": {
        "geocode": env("API_RATE_GEOCODE"),
        "plan": env("API_RATE_PLAN"),
    },
    # Proxies in front of the app; the client IP is taken from X-Forwarded-For.
    "NUM_PROXIES": env("DJANGO_NUM_PROXIES"),
}

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True

# Static files: Django's own under /static/, and the built React app
# (copied to `frontend_dist/` in the Docker image) served from the root.
STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
FRONTEND_DIST_DIR = BASE_DIR / "frontend_dist"
if FRONTEND_DIST_DIR.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIST_DIR

_VITE_HASHED_ASSET = re.compile(r"^.+[.-][0-9A-Za-z_-]{8,12}\.\w+$")


def WHITENOISE_IMMUTABLE_FILE_TEST(path: str, url: str) -> bool:
    """Vite fingerprints files in /assets/, so browsers can cache them forever."""
    return url.startswith("/assets/") and bool(_VITE_HASHED_ASSET.match(url))


# HTTPS ends at the host's proxy (Render), which sets X-Forwarded-Proto
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_CONTENT_TYPE_NOSNIFF = True

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "handlers": {"console": {"class": "logging.StreamHandler"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    # httpx logs every request URL at INFO, and TomTom takes its key as a query
    # parameter: keep those lines out of the logs.
    "loggers": {
        "httpx": {"level": "WARNING"},
        "httpcore": {"level": "WARNING"},
    },
}
