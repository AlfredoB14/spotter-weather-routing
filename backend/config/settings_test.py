"""Settings for the test suite: deterministic, offline, no real keys."""

import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-only-not-a-secret")

from .settings import *  # noqa: F403

TOMTOM_API_KEY = "test-key"
