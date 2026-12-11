"""POST /api/trips/plan: validation, error mapping and a full run over mocked HTTP."""

from collections.abc import Iterator
from datetime import timedelta

import httpx
import pytest
import respx
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from tests.fakes import (
    FakeRouter,
    FakeWeather,
    open_meteo_handler,
    straight_route,
    tomtom_route_json,
)
from trips.api import views
from trips.providers.errors import NoRouteFound, ProviderError, ProviderUnavailable
from trips.providers.openmeteo import FORECAST_URL

URL = "/api/trips/plan"
ROUTE = straight_route([(35.0, -97.0), (36.0, -97.0)])


def body(**overrides: object) -> dict:
    departure = (timezone.now() + timedelta(hours=2)).replace(microsecond=0)
    return {
        "origin": {"lat": 35.0, "lon": -97.0, "label": "Origin"},
        "destination": {"lat": 36.0, "lon": -97.0, "label": "Destination"},
        "departure_at": departure.isoformat(),
        "load_lb": 30_000,
        "hos": True,
        **overrides,
    }


@pytest.fixture
def api() -> APIClient:
    return APIClient()


@pytest.fixture
def providers(monkeypatch: pytest.MonkeyPatch) -> Iterator[dict]:
    """Swap the real clients for fakes; tests can replace either one."""
    fakes = {"router": FakeRouter([ROUTE]), "weather": FakeWeather()}
    monkeypatch.setattr(views, "get_router", lambda: fakes["router"])
    monkeypatch.setattr(views, "get_weather", lambda: fakes["weather"])
    yield fakes


class TestValidation:
    @pytest.mark.parametrize(
        ("overrides", "field"),
        [
            ({"origin": {"lat": 95, "lon": -97}}, "origin"),
            ({"destination": {"lat": 35, "lon": -181}}, "destination"),
            ({"load_lb": -1}, "load_lb"),
            ({"load_lb": 80_001}, "load_lb"),
            ({"load_lb": "heavy"}, "load_lb"),
            ({"departure_at": "tomorrow"}, "departure_at"),
            ({"destination": {"lat": 35.001, "lon": -97.001}}, "destination"),
        ],
    )
    def test_rejects_bad_input(
        self, api: APIClient, providers: dict, overrides: dict, field: str
    ) -> None:
        response = api.post(URL, body(**overrides), format="json")
        assert response.status_code == 400
        assert field in response.json()
        assert providers["router"].calls == []

    @pytest.mark.parametrize(
        ("delta", "message"),
        [(timedelta(hours=-2), "1 hour in the past"), (timedelta(days=8), "next 7 days")],
    )
    def test_departure_window(
        self, api: APIClient, providers: dict, delta: timedelta, message: str
    ) -> None:
        departure = (timezone.now() + delta).isoformat()
        response = api.post(URL, body(departure_at=departure), format="json")
        assert response.status_code == 400
        assert message in response.json()["departure_at"][0]

    def test_required_fields(self, api: APIClient, providers: dict) -> None:
        response = api.post(URL, {}, format="json")
        assert response.status_code == 400
        assert set(response.json()) == {"origin", "destination", "departure_at", "load_lb"}

    def test_only_post(self, api: APIClient) -> None:
        assert api.get(URL).status_code == 405


class TestSuccess:
    def test_plans_with_the_validated_trip(self, api: APIClient, providers: dict) -> None:
        response = api.post(URL, body(hos=False), format="json")
        assert response.status_code == 200
        data = response.json()
        assert [r["id"] for r in data["routes"]] == ["A"]
        assert data["recommendation"]["25"]["route_id"] == "A"
        assert data["trip"]["hos"] is False
        call = providers["router"].calls[0]
        assert call["origin"] == (35.0, -97.0)
        assert call["load_lb"] == 30_000

    def test_departure_without_offset_is_utc(self, api: APIClient, providers: dict) -> None:
        naive = (timezone.now() + timedelta(hours=3)).replace(tzinfo=None, microsecond=0)
        response = api.post(URL, body(departure_at=naive.isoformat()), format="json")
        assert response.status_code == 200
        assert response.json()["trip"]["departure_at"] == naive.isoformat() + "Z"


class TestProviderErrors:
    @pytest.mark.parametrize(
        ("error", "status", "detail"),
        [
            (NoRouteFound("TomTom", "no truck route connects these locations"), 422, "No truck"),
            (ProviderUnavailable("Open-Meteo", "rate limit reached"), 503, "Rate limit"),
            (ProviderError("TomTom", "the routing request failed (400)"), 502, "The routing"),
        ],
    )
    def test_maps_to_status_codes(
        self, api: APIClient, providers: dict, error: Exception, status: int, detail: str
    ) -> None:
        providers["router"] = FakeRouter(error=error)
        response = api.post(URL, body(), format="json")
        assert response.status_code == status
        assert response.json()["detail"].startswith(detail)
        assert response.json()["source"] == error.provider
        assert (response.headers.get("Retry-After") == "60") is (status == 503)

    @override_settings(TOMTOM_API_KEY="")
    def test_missing_routing_key(self, api: APIClient) -> None:
        views.get_router.cache_clear()
        try:
            response = api.post(URL, body(), format="json")
        finally:
            views.get_router.cache_clear()
        assert response.status_code == 502
        assert response.json()["detail"] == "The routing API key is not configured."


class TestOverMockedHttp:
    """Real TomTom and Open-Meteo clients; only the network is mocked."""

    @respx.mock
    def test_full_plan(self, api: APIClient) -> None:
        lines = [
            [(35.0, -97.0), (36.0, -97.0)],
            [(35.0, -97.0), (35.5, -96.5), (36.0, -97.0)],
            [(35.0, -97.0), (35.5, -97.5), (36.0, -97.0)],
        ]
        tomtom = respx.get(url__regex=r"https://api\.tomtom\.com/routing/").mock(
            return_value=httpx.Response(
                200, json={"routes": [tomtom_route_json(line) for line in lines]}
            )
        )
        weather = respx.get(FORECAST_URL).mock(side_effect=open_meteo_handler())
        views.get_router.cache_clear()
        views.get_weather.cache_clear()
        try:
            response = api.post(URL, body(), format="json")
        finally:
            views.get_router.cache_clear()
            views.get_weather.cache_clear()

        assert response.status_code == 200
        data = response.json()
        assert [r["id"] for r in data["routes"]] == ["A", "B", "C"]
        assert data["recommendation"]["25"]["route_id"] == "A"  # calm: fastest wins
        assert tomtom.call_count == 1  # three distinct routes: no fill requests
        assert weather.call_count >= 1
        assert data["weather"]["locations"] <= 400
        assert "key=" not in response.content.decode()
