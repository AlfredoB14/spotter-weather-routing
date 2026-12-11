"""Errors raised by the clients of external services.

Each error carries the HTTP status the API should answer with, so views can
map them without knowing which service failed. Messages are safe to show to
users: they never include URLs, keys or upstream response bodies.
"""

from __future__ import annotations


class ProviderError(Exception):
    """An external service failed or answered something unusable."""

    status_code = 502

    def __init__(self, provider: str, message: str) -> None:
        super().__init__(f"{provider}: {message}")
        self.provider = provider
        self.message = message


class ProviderUnavailable(ProviderError):
    """A temporary failure (rate limit, timeout, outage): retrying later may work."""

    status_code = 503


class NoRouteFound(ProviderError):
    """The request was valid, but no truck route connects the two points."""

    status_code = 422
