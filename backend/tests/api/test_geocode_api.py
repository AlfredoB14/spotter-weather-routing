"""GET /api/geocode: input limits, results and error mapping (search is faked)."""

import pytest
from django.test import override_settings
from rest_framework.test import APIClient

from trips.api import views
from trips.providers.errors import ProviderError, ProviderUnavailable
from trips.providers.tomtom import PlaceMatch

URL = "/api/geocode"


class FakeSearch:
    def __init__(self, error: Exception | None = None) -> None:
        self.error = error
        self.queries: list[str] = []

    def search(self, query: str) -> list[PlaceMatch]:
        self.queries.append(query)
        if self.error:
            raise self.error
        return [PlaceMatch("Springfield, IL", 39.8, -89.65, "Geography")]


@pytest.fixture
def search(monkeypatch: pytest.MonkeyPatch) -> FakeSearch:
    fake = FakeSearch()
    monkeypatch.setattr(views, "get_search", lambda: fake)
    return fake


def test_returns_matches(search: FakeSearch) -> None:
    response = APIClient().get(URL, {"q": "  Springfield   IL "})
    assert response.status_code == 200
    assert response.json() == {
        "results": [{"label": "Springfield, IL", "lat": 39.8, "lon": -89.65, "kind": "Geography"}]
    }
    assert search.queries == ["Springfield IL"]


@pytest.mark.parametrize("query", ["", "ab", "   a  ", "x" * 101])
def test_rejects_too_short_or_long(search: FakeSearch, query: str) -> None:
    response = APIClient().get(URL, {"q": query})
    assert response.status_code == 400
    assert response.json() == {"q": ["Type 3 to 100 characters."]}
    assert search.queries == []


@pytest.mark.parametrize(
    ("error", "status"),
    [
        (ProviderUnavailable("TomTom", "rate limit reached, try again in a minute"), 503),
        (ProviderError("TomTom", "the search API key was rejected"), 502),
    ],
)
def test_provider_errors(
    monkeypatch: pytest.MonkeyPatch, error: ProviderError, status: int
) -> None:
    monkeypatch.setattr(views, "get_search", lambda: FakeSearch(error))
    response = APIClient().get(URL, {"q": "Springfield"})
    assert response.status_code == status
    assert response.json()["source"] == "TomTom"


def test_only_get() -> None:
    assert APIClient().post(URL, {}, format="json").status_code == 405


@override_settings(TOMTOM_API_KEY="")
def test_missing_key() -> None:
    views.get_search.cache_clear()
    try:
        response = APIClient().get(URL, {"q": "Springfield"})
    finally:
        views.get_search.cache_clear()
    assert response.status_code == 502
    assert response.json()["detail"] == "The search API key is not configured."
