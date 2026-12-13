"""Per-client rate limits on the endpoints that spend provider quota."""

from collections.abc import Iterator

import pytest
from django.core.cache import cache
from rest_framework.test import APIClient

from trips.api import views


class NoMatches:
    def search(self, query: str) -> list:
        return []


@pytest.fixture(autouse=True)
def limits(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    rates = {"geocode": "2/min", "plan": "1/min"}
    for throttle in (views.GeocodeThrottle, views.PlanThrottle):
        monkeypatch.setattr(throttle, "THROTTLE_RATES", rates)
    monkeypatch.setattr(views, "get_search", lambda: NoMatches())
    cache.clear()
    yield
    cache.clear()


def get(client: APIClient, ip: str = "203.0.113.7"):
    return client.get("/api/geocode", {"q": "denver"}, REMOTE_ADDR=ip)


def test_geocode_allows_the_rate_then_429_with_retry_after() -> None:
    client = APIClient()
    assert [get(client).status_code for _ in range(2)] == [200, 200]
    response = get(client)
    assert response.status_code == 429
    assert 0 < int(response["Retry-After"]) <= 60
    assert "throttled" in response.json()["detail"]


def test_each_client_has_its_own_count() -> None:
    client = APIClient()
    for _ in range(2):
        get(client)
    assert get(client).status_code == 429
    assert get(client, ip="198.51.100.4").status_code == 200


def test_plan_is_limited_before_validation() -> None:
    client = APIClient()
    assert client.post("/api/trips/plan", {}, format="json").status_code == 400
    assert client.post("/api/trips/plan", {}, format="json").status_code == 429


def test_geocode_and_plan_counts_are_separate() -> None:
    client = APIClient()
    client.post("/api/trips/plan", {}, format="json")
    assert get(client, ip="127.0.0.1").status_code == 200


def test_client_ip_comes_from_the_proxy_header(monkeypatch: pytest.MonkeyPatch) -> None:
    from rest_framework.settings import api_settings

    monkeypatch.setattr(api_settings, "NUM_PROXIES", 1)
    client = APIClient()
    proxied = {"REMOTE_ADDR": "10.0.0.1"}
    for ip in ("203.0.113.7", "203.0.113.7"):
        client.get("/api/geocode", {"q": "denver"}, HTTP_X_FORWARDED_FOR=ip, **proxied)
    blocked = client.get(
        "/api/geocode", {"q": "denver"}, HTTP_X_FORWARDED_FOR="203.0.113.7", **proxied
    )
    other = client.get(
        "/api/geocode", {"q": "denver"}, HTTP_X_FORWARDED_FOR="198.51.100.4", **proxied
    )
    assert (blocked.status_code, other.status_code) == (429, 200)
