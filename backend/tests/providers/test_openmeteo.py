"""Open-Meteo client against mocked HTTP with synthetic forecasts."""

import uuid
from collections.abc import Iterator
from datetime import date, datetime

import httpx
import pytest
import respx
from django.core.cache.backends.locmem import LocMemCache

from tests.fakes import open_meteo_handler, open_meteo_result
from trips.providers.errors import ProviderError, ProviderUnavailable
from trips.providers.openmeteo import CHUNK_SIZE, FORECAST_URL, OpenMeteoClient

START, END = date(2026, 12, 11), date(2026, 12, 12)
HOURS = 48


def by_latitude(lat: float, lon: float, moment: datetime) -> tuple:
    """Wind grows with latitude so locations can be told apart."""
    return (lat, lat + 10, 0.1, 0.2, 0.0)


echo = open_meteo_handler(by_latitude)


def forecast(lat: float, lon: float) -> dict:
    return open_meteo_result(lat, lon, START, END, by_latitude)


@pytest.fixture(scope="module")
def http() -> Iterator[httpx.Client]:
    with httpx.Client() as client:
        yield client


@pytest.fixture
def weather(http: httpx.Client) -> OpenMeteoClient:
    return OpenMeteoClient(client=http, cache=LocMemCache(f"test-{uuid.uuid4()}", {}))


def grid(n: int) -> list:
    return [(30 + k * 0.1, -97.0) for k in range(n)]


class TestRequests:
    @respx.mock
    def test_asks_for_hourly_risk_variables_in_us_units(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        weather.hourly([(35.1, -97.5), (36.0, -96.25)], START, END)
        params = mock.calls.last.request.url.params
        assert params["latitude"] == "35.1000,36.0000"
        assert params["longitude"] == "-97.5000,-96.2500"
        assert params["hourly"] == "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
        assert params["wind_speed_unit"] == "mph"
        assert params["precipitation_unit"] == "inch"
        assert params["timezone"] == "GMT"
        assert params["timeformat"] == "unixtime"
        assert params["start_date"] == "2026-12-11"
        assert params["end_date"] == "2026-12-12"

    @respx.mock
    def test_parses_each_location_in_order(self, weather: OpenMeteoClient) -> None:
        respx.get(FORECAST_URL).mock(side_effect=echo)
        result = weather.hourly([(35.1, -97.5), (36.0, -96.25)], START, END)
        assert result[(35.1, -97.5)].wind_mph[0] == 35.1
        assert result[(36.0, -96.25)].gust_mph[0] == 46.0
        assert result[(36.0, -96.25)].rain_in[0] == 0.3
        assert result[(36.0, -96.25)].hours == HOURS

    @respx.mock
    def test_single_location_answer_is_an_object(self, weather: OpenMeteoClient) -> None:
        respx.get(FORECAST_URL).mock(side_effect=echo)
        assert list(weather.hourly([(35.1, -97.5)], START, END)) == [(35.1, -97.5)]

    @respx.mock
    def test_splits_many_locations_into_chunks(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        locations = grid(2 * CHUNK_SIZE + 50)
        result = weather.hourly(locations, START, END)
        sizes = sorted(len(c.request.url.params["latitude"].split(",")) for c in mock.calls)
        assert sizes == [50, CHUNK_SIZE, CHUNK_SIZE]
        assert set(result) == set(locations)

    @respx.mock
    def test_repeated_locations_are_fetched_once(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        weather.hourly([(35.1, -97.5), (35.1, -97.5)], START, END)
        assert mock.calls.last.request.url.params["latitude"] == "35.1000"

    def test_rejects_a_reversed_range(self, weather: OpenMeteoClient) -> None:
        with pytest.raises(ValueError, match="before"):
            weather.hourly([(35.1, -97.5)], END, START)


class TestCache:
    @respx.mock
    def test_second_call_uses_the_cache(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        first = weather.hourly(grid(3), START, END)
        second = weather.hourly(grid(3), START, END)
        assert mock.call_count == 1
        assert first == second

    @respx.mock
    def test_only_missing_locations_are_fetched(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        weather.hourly(grid(2), START, END)
        weather.hourly(grid(3), START, END)
        assert mock.call_count == 2
        assert mock.calls.last.request.url.params["latitude"] == "30.2000"

    @respx.mock
    def test_another_date_range_is_another_entry(self, weather: OpenMeteoClient) -> None:
        mock = respx.get(FORECAST_URL).mock(side_effect=echo)
        weather.hourly(grid(1), START, END)
        weather.hourly(grid(1), START, START)
        assert mock.call_count == 2


class TestErrors:
    @pytest.mark.parametrize(
        ("response", "error", "message"),
        [
            (
                httpx.Response(429, json={"error": True, "reason": "limit"}),
                ProviderUnavailable,
                "rate limit",
            ),
            (httpx.Response(502), ProviderUnavailable, "unavailable"),
            (
                httpx.Response(400, json={"error": True, "reason": "end_date out of range"}),
                ProviderError,
                r"failed \(400\)",
            ),
            (httpx.Response(400, text="<html>"), ProviderError, r"failed \(400\)"),
            (httpx.Response(200, text="not json"), ProviderError, "unexpected"),
            (httpx.Response(200, json=[forecast(1, 1)] * 3), ProviderError, "unexpected"),
            (httpx.Response(200, json={"hourly": {"time": []}}), ProviderError, "unexpected"),
        ],
    )
    @respx.mock
    def test_maps_responses_to_errors(
        self, weather: OpenMeteoClient, response: httpx.Response, error: type, message: str
    ) -> None:
        respx.get(FORECAST_URL).mock(return_value=response)
        with pytest.raises(error, match=message) as caught:
            weather.hourly(grid(2), START, END)
        assert type(caught.value) is error

    @pytest.mark.parametrize(
        ("exception", "message"),
        [(httpx.ReadTimeout("slow"), "timed out"), (httpx.ConnectError("down"), "could not reach")],
    )
    @respx.mock
    def test_network_failures_are_temporary(
        self, weather: OpenMeteoClient, exception: Exception, message: str
    ) -> None:
        respx.get(FORECAST_URL).mock(side_effect=exception)
        with pytest.raises(ProviderUnavailable, match=message):
            weather.hourly(grid(1), START, END)

    @respx.mock
    def test_failures_are_not_cached(self, weather: OpenMeteoClient) -> None:
        route = respx.get(FORECAST_URL).mock(return_value=httpx.Response(503))
        with pytest.raises(ProviderUnavailable):
            weather.hourly(grid(1), START, END)
        route.mock(side_effect=echo)
        assert list(weather.hourly(grid(1), START, END)) == grid(1)
