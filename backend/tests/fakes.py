"""Synthetic provider data shared by tests: no real API calls, no real data."""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import UTC, date, datetime, timedelta

import httpx

from trips.domain.geometry import METERS_PER_MILE, LatLon, cumulative_mi
from trips.domain.route import Route
from trips.domain.weather_lookup import HourlySeries

# (lat, lon, moment) -> (wind_mph, gust_mph, rain_in, showers_in, snow_in)
type WeatherFn = Callable[[float, float, datetime], tuple[float, float, float, float, float]]


def tomtom_route_json(points: Sequence[LatLon], mph: float = 55.0, every: int = 3) -> dict:
    """A route in TomTom's response shape, with sparse ``progress`` entries."""
    miles = cumulative_mi(points)
    meters = [m * METERS_PER_MILE for m in miles]
    seconds = [m / mph * 3600 for m in miles]
    indices = sorted({*range(0, len(points), every), len(points) - 1})
    return {
        "summary": {
            "lengthInMeters": round(meters[-1]),
            "travelTimeInSeconds": round(seconds[-1]),
            "trafficDelayInSeconds": 120,
        },
        "legs": [{"points": [{"latitude": lat, "longitude": lon} for lat, lon in points]}],
        "progress": [
            {"pointIndex": i, "distanceInMeters": meters[i], "travelTimeInSeconds": seconds[i]}
            for i in indices
        ],
    }


def straight_route(points: Sequence[LatLon], source: str = "fastest", mph: float = 55.0) -> Route:
    """A route driven at a constant speed along ``points``."""
    miles = cumulative_mi(points)[-1]
    return Route.from_progress(
        source, points, [], length_m=miles * METERS_PER_MILE, travel_s=miles / mph * 3600
    )


def calm(lat: float, lon: float, moment: datetime) -> tuple[float, float, float, float, float]:
    return (5.0, 8.0, 0.0, 0.0, 0.0)


def open_meteo_result(lat: float, lon: float, start: date, end: date, fn: WeatherFn) -> dict:
    """One location's answer, hourly from ``start`` 00:00 to ``end`` 23:00 UTC."""
    first = datetime(start.year, start.month, start.day, tzinfo=UTC)
    hours = ((end - start).days + 1) * 24
    moments = [first + timedelta(hours=h) for h in range(hours)]
    values = [fn(lat, lon, m) for m in moments]
    return {
        "latitude": lat,
        "longitude": lon,
        "hourly": {
            "time": [int(m.timestamp()) for m in moments],
            "wind_speed_10m": [v[0] for v in values],
            "wind_gusts_10m": [v[1] for v in values],
            "rain": [v[2] for v in values],
            "showers": [v[3] for v in values],
            "snowfall": [v[4] for v in values],
        },
    }


def open_meteo_handler(fn: WeatherFn = calm) -> Callable[[httpx.Request], httpx.Response]:
    """respx side effect answering like Open-Meteo for the requested coordinates."""

    def handler(request: httpx.Request) -> httpx.Response:
        params = request.url.params
        lats = [float(v) for v in params["latitude"].split(",")]
        lons = [float(v) for v in params["longitude"].split(",")]
        start, end = (
            date.fromisoformat(params["start_date"]),
            date.fromisoformat(params["end_date"]),
        )
        results = [
            open_meteo_result(lat, lon, start, end, fn) for lat, lon in zip(lats, lons, strict=True)
        ]
        return httpx.Response(200, json=results[0] if len(results) == 1 else results)

    return handler


class FakeWeather:
    """In-memory weather provider driven by a function of place and time."""

    source = "Open-Meteo"
    synthetic = False

    def __init__(self, fn: WeatherFn = calm) -> None:
        self.fn = fn
        self.calls: list[tuple[list[LatLon], date, date]] = []

    def hourly(
        self, locations: Sequence[LatLon], start: date, end: date
    ) -> dict[LatLon, HourlySeries]:
        self.calls.append((list(locations), start, end))
        return {
            loc: HourlySeries.from_open_meteo(
                open_meteo_result(loc[0], loc[1], start, end, self.fn)["hourly"]
            )
            for loc in locations
        }


class FakeRouter:
    def __init__(self, routes: Sequence[Route] = (), error: Exception | None = None) -> None:
        self._routes = list(routes)
        self._error = error
        self.calls: list[dict] = []

    def routes(self, origin: LatLon, destination: LatLon, **kwargs: object) -> list[Route]:
        self.calls.append({"origin": origin, "destination": destination, **kwargs})
        if self._error is not None:
            raise self._error
        return self._routes
