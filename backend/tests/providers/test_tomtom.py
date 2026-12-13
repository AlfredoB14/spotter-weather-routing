"""TomTom client against mocked HTTP with synthetic routes (no real API calls)."""

import uuid
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta, timezone

import httpx
import pytest
import respx
from django.core.cache.backends.locmem import LocMemCache

from tests.fakes import tomtom_route_json
from trips.domain.geometry import cumulative_mi
from trips.providers.errors import NoRouteFound, ProviderError, ProviderUnavailable
from trips.providers.tomtom import (
    PlaceMatch,
    TomTomRouter,
    TomTomSearch,
    depart_at,
    gross_weight_kg,
)

ROUTE_URL = r"https://api\.tomtom\.com/routing/1/calculateRoute/.+/json"
NOW = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)
DEPARTURE = NOW + timedelta(hours=2)
ORIGIN, DESTINATION = (40.0, -100.0), (42.0, -100.0)
CENTRAL = timezone(timedelta(hours=-6))


def line(lon: float, n: int = 12) -> list:
    """Synthetic route due north from ORIGIN's latitude to DESTINATION's."""
    return [(40.0 + 2 * k / (n - 1), lon) for k in range(n)]


def answer(*routes: list) -> httpx.Response:
    payload = {"formatVersion": "0.0.12", "routes": [tomtom_route_json(r) for r in routes]}
    return httpx.Response(200, json=payload)


def by_route_type(responses: dict) -> respx.Route:
    """Mock that answers according to the request's ``routeType``."""

    def handler(request: httpx.Request) -> httpx.Response:
        result = responses[request.url.params["routeType"]]
        if isinstance(result, Exception):
            raise result
        return result

    return respx.get(url__regex=ROUTE_URL).mock(side_effect=handler)


@pytest.fixture(scope="module")
def router() -> Iterator[TomTomRouter]:
    # One client for the module: building its TLS context takes ~0.15 s.
    with httpx.Client() as client:
        yield TomTomRouter("test-key", client=client)


def plan(router: TomTomRouter, **overrides: object) -> list:
    kwargs = {"departure": DEPARTURE, "load_lb": 35_000, "now": NOW, **overrides}
    return router.routes(ORIGIN, DESTINATION, **kwargs)


class TestRequest:
    @respx.mock
    def test_asks_for_a_truck_route_with_timing_per_point(self, router: TomTomRouter) -> None:
        mock = by_route_type({"fastest": answer(line(-100), line(-99), line(-98))})
        plan(router)

        request = mock.calls.last.request
        params = request.url.params
        assert "/calculateRoute/40.000000,-100.000000:42.000000,-100.000000/json" in str(
            request.url
        )
        assert params["key"] == "test-key"
        assert params["travelMode"] == "truck"
        assert params["vehicleCommercial"] == "true"
        assert params["vehicleWeight"] == str(gross_weight_kg(35_000))
        assert params["departAt"] == "2026-12-11T14:00:00+00:00"
        assert params["traffic"] == "true"
        assert params["routeType"] == "fastest"
        assert params["maxAlternatives"] == "2"
        assert params["routeRepresentation"] == "polyline"
        assert params.get_list("extendedRouteRepresentation") == ["travelTime", "distance"]

    def test_gross_weight_adds_the_tare_and_converts_to_kg(self) -> None:
        assert gross_weight_kg(0) == 14_969  # 33,000 lb
        assert gross_weight_kg(47_000) == 36_287  # 80,000 lb, the federal limit

    @pytest.mark.parametrize(
        ("departure", "expected"),
        [
            (NOW - timedelta(minutes=30), "now"),
            (NOW, "now"),
            (NOW + timedelta(seconds=59), "now"),
            (NOW + timedelta(hours=3), "2026-12-11T15:00:00+00:00"),
            (datetime(2026, 12, 11, 5, 0, tzinfo=CENTRAL), "now"),  # 11:00 UTC
        ],
    )
    def test_depart_at(self, departure: datetime, expected: str) -> None:
        assert depart_at(departure, NOW) == expected

    def test_future_departure_is_sent_in_utc(self) -> None:
        departure = datetime(2026, 12, 11, 10, 0, tzinfo=CENTRAL)
        assert depart_at(departure, NOW) == "2026-12-11T16:00:00+00:00"

    def test_needs_an_api_key(self) -> None:
        with pytest.raises(ProviderError, match="not configured"):
            TomTomRouter("")


class TestRoutes:
    @respx.mock
    def test_three_distinct_routes_need_one_request(self, router: TomTomRouter) -> None:
        mock = by_route_type({"fastest": answer(line(-100), line(-99), line(-98))})
        routes = plan(router)
        assert mock.call_count == 1
        assert [r.source for r in routes] == ["fastest", "alternative", "alternative"]

    @respx.mock
    def test_parses_geometry_miles_and_time(self, router: TomTomRouter) -> None:
        by_route_type({"fastest": answer(line(-100), line(-99), line(-98))})
        route = plan(router)[0]
        expected_miles = cumulative_mi(line(-100))[-1]
        assert route.path.points[0] == ORIGIN
        assert route.path.points[-1] == DESTINATION
        assert route.length_mi == pytest.approx(expected_miles)
        assert route.drive_time_s == pytest.approx(expected_miles / 55 * 3600)
        assert route.drive_s_at(expected_miles / 2) == pytest.approx(route.drive_time_s / 2)
        assert route.traffic_delay_s == 120

    @respx.mock
    def test_fills_with_eco_and_shortest_without_duplicates(self, router: TomTomRouter) -> None:
        mock = by_route_type(
            {
                "fastest": answer(line(-100)),
                "eco": answer(line(-100)),  # same as the fastest: dropped
                "shortest": answer(line(-99)),
            }
        )
        routes = plan(router)
        assert mock.call_count == 3
        assert [r.source for r in routes] == ["fastest", "shortest"]

    @respx.mock
    def test_fill_order_is_eco_then_shortest(self, router: TomTomRouter) -> None:
        by_route_type(
            {
                "fastest": answer(line(-100)),
                "eco": answer(line(-99)),
                "shortest": answer(line(-98)),
            }
        )
        assert [r.source for r in plan(router)] == ["fastest", "eco", "shortest"]

    @respx.mock
    def test_fill_failures_keep_the_routes_found(self, router: TomTomRouter) -> None:
        by_route_type(
            {
                "fastest": answer(line(-100), line(-99)),
                "eco": httpx.Response(500),
                "shortest": httpx.ReadTimeout("slow"),
            }
        )
        assert [r.source for r in plan(router)] == ["fastest", "alternative"]


class TestErrors:
    @pytest.mark.parametrize(
        ("response", "error", "message"),
        [
            (httpx.Response(429), ProviderUnavailable, "rate limit"),
            (httpx.Response(503), ProviderUnavailable, "unavailable"),
            (httpx.Response(403, json={"detailedError": {}}), ProviderError, "key was rejected"),
            (
                httpx.Response(
                    400,
                    json={
                        "detailedError": {
                            "code": "NO_ROUTE_FOUND",
                            "message": "Engine error while executing route request",
                        }
                    },
                ),
                NoRouteFound,
                "no truck route",
            ),
            (
                httpx.Response(
                    400,
                    json={
                        "detailedError": {
                            "code": "BAD_INPUT",
                            "details": [{"code": "MAP_MATCHING_FAILURE"}],
                        }
                    },
                ),
                NoRouteFound,
                "no truck route",
            ),
            (
                httpx.Response(400, json={"error": {"description": "NO_ROUTE_FOUND"}}),
                NoRouteFound,
                "no truck route",
            ),
            (
                httpx.Response(400, json={"detailedError": {"code": "BAD_INPUT"}}),
                ProviderError,
                r"failed \(400\)",
            ),
            (httpx.Response(400, text="not json"), ProviderError, r"failed \(400\)"),
            (httpx.Response(400, json=["odd"]), ProviderError, r"failed \(400\)"),
            (httpx.Response(200, json={"routes": []}), NoRouteFound, "no truck route"),
            (httpx.Response(200, text="not json"), ProviderError, "unexpected answer"),
            (httpx.Response(200, json={"routes": [{"legs": []}]}), ProviderError, "unexpected"),
        ],
    )
    @respx.mock
    def test_maps_responses_to_errors(
        self, router: TomTomRouter, response: httpx.Response, error: type, message: str
    ) -> None:
        respx.get(url__regex=ROUTE_URL).mock(return_value=response)
        with pytest.raises(error, match=message) as caught:
            plan(router)
        assert type(caught.value) is error
        assert "test-key" not in str(caught.value)

    @pytest.mark.parametrize(
        ("exception", "message"),
        [
            (httpx.ConnectTimeout("slow"), "timed out"),
            (httpx.ReadTimeout("slow"), "timed out"),
            (httpx.ConnectError("refused"), "could not reach"),
        ],
    )
    @respx.mock
    def test_network_failures_are_temporary(
        self, router: TomTomRouter, exception: Exception, message: str
    ) -> None:
        respx.get(url__regex=ROUTE_URL).mock(side_effect=exception)
        with pytest.raises(ProviderUnavailable, match=message):
            plan(router)

    def test_error_status_codes(self) -> None:
        assert ProviderError.status_code == 502
        assert ProviderUnavailable.status_code == 503
        assert NoRouteFound.status_code == 422


SEARCH_URL = r"https://api\.tomtom\.com/search/2/search/.+\.json"


def search_json(*results: dict) -> httpx.Response:
    return httpx.Response(200, json={"summary": {}, "results": list(results)})


CITY = {
    "type": "Geography",
    "entityType": "Municipality",
    "address": {"municipality": "Springfield", "freeformAddress": "Springfield, IL"},
    "position": {"lat": 39.8, "lon": -89.65},
}
POI = {
    "type": "POI",
    "poi": {"name": "Example Truck Stop"},
    "address": {"freeformAddress": "100 Main St, Springfield, IL 62701"},
    "position": {"lat": 39.79, "lon": -89.64},
}


class TestSearch:
    @pytest.fixture
    def search(self) -> Iterator[TomTomSearch]:
        with httpx.Client() as client:
            yield TomTomSearch(
                "test-key", client=client, cache=LocMemCache(f"t-{uuid.uuid4()}", {})
            )

    @respx.mock
    def test_typeahead_search_in_the_us(self, search: TomTomSearch) -> None:
        mock = respx.get(url__regex=SEARCH_URL).mock(return_value=search_json(CITY, POI))
        matches = search.search("  springfield   il ")
        request = mock.calls.last.request
        assert request.url.raw_path.startswith(b"/search/2/search/springfield%20il.json?")
        assert request.url.params["typeahead"] == "true"
        assert request.url.params["countrySet"] == "US"
        assert request.url.params["limit"] == "5"
        assert matches == [
            PlaceMatch("Springfield, IL", 39.8, -89.65, "Geography"),
            PlaceMatch(
                "Example Truck Stop, 100 Main St, Springfield, IL 62701", 39.79, -89.64, "POI"
            ),
        ]

    @respx.mock
    def test_query_with_slashes_is_escaped(self, search: TomTomSearch) -> None:
        mock = respx.get(url__regex=SEARCH_URL).mock(return_value=search_json())
        search.search("I-35/I-80")
        assert mock.calls.last.request.url.raw_path.startswith(b"/search/2/search/I-35%2FI-80.json")

    @respx.mock
    def test_same_query_is_cached(self, search: TomTomSearch) -> None:
        mock = respx.get(url__regex=SEARCH_URL).mock(return_value=search_json(CITY))
        search.search("Springfield")
        assert search.search("springfield ") == [
            PlaceMatch("Springfield, IL", 39.8, -89.65, "Geography")
        ]
        assert mock.call_count == 1

    @pytest.mark.parametrize(
        ("response", "error", "message"),
        [
            (httpx.Response(429), ProviderUnavailable, "rate limit"),
            (httpx.Response(403), ProviderError, "search API key was rejected"),
            (
                httpx.Response(400, json={"detailedError": {"code": "NO_ROUTE_FOUND"}}),
                ProviderError,
                r"search request failed \(400\)",
            ),
            (httpx.Response(200, json={"results": [{"address": {}}]}), ProviderError, "unexpected"),
        ],
    )
    @respx.mock
    def test_errors(
        self, search: TomTomSearch, response: httpx.Response, error: type, message: str
    ) -> None:
        respx.get(url__regex=SEARCH_URL).mock(return_value=response)
        with pytest.raises(error, match=message) as caught:
            search.search("Springfield")
        assert type(caught.value) is error

    @respx.mock
    def test_timeout(self, search: TomTomSearch) -> None:
        respx.get(url__regex=SEARCH_URL).mock(side_effect=httpx.ReadTimeout("slow"))
        with pytest.raises(ProviderUnavailable, match="search service timed out"):
            search.search("Springfield")

    def test_needs_an_api_key(self) -> None:
        with pytest.raises(ProviderError, match="search API key is not configured"):
            TomTomSearch("")
