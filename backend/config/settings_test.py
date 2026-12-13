"""Settings for the test suite: deterministic, offline, no real keys."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")

from .settings import *  # noqa: F403

TOMTOM_API_KEY = "test-key"
# Always in-process: tests never need (or reach) a Redis server.
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
# No rate limits by default; tests/api/test_throttling.py turns them on.
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"geocode": None, "plan": None}}  # noqa: F405
