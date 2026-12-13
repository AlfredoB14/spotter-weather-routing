"""A synthetic winter storm for demos and screen recordings.

Real forecasts are often calm, and then every route is Low. With
``WEATHER_SCENARIO=winter_storm`` the API swaps Open-Meteo for this provider.
It answers in the same shape but invents the weather: a cold front that starts
over the southern Plains when the plan is made and moves east at about 25 mph,
with snow north of 37°N, rain south of it and a gale at its core. Every level of
the risk table shows up, including the load rules. Plans made with it are marked
``synthetic``, and the UI says so. Production never sets the variable.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, time

from trips.domain.geometry import LatLon
from trips.domain.weather_lookup import HOUR_S, HourlySeries

SOURCE = "Demo winter storm (synthetic)"

# Where the front is when the plan is made, and how it moves.
FRONT_START_LON = -101.0
FRONT_SPEED_DEG_PER_H = 0.45  # about 25 mph at 37°N
FRONT_TILT = 0.5  # degrees of longitude per degree of latitude: the north runs ahead
STORM_LATS = (30.0, 46.0)
SNOW_NORTH_OF = 37.0

# (degrees of longitude from the front, wind mph, rain in/h, snow in/h), nearest first.
BANDS = (
    (0.6, 40.0, 0.70, 2.4),  # core: High wind, Severe rain or snow
    (1.4, 30.0, 0.32, 1.3),  # Moderate wind, High rain or snow
    (2.4, 22.0, 0.15, 0.6),  # Low wind, Moderate rain or snow
)
# Inside the core between these latitudes the wind is a gale: Severe, or No Travel
# with more than 30,000 lb.
GALE_LATS, GALE_WIND_MPH = (35.5, 38.5), 48.0
# Right on the front in this stretch it is No Travel for any load.
EYE_LATS, EYE_DEG, EYE_WIND_MPH = (36.5, 37.5), 0.3, 57.0
GUST_FACTOR = 1.35


@dataclass(frozen=True)
class Weather:
    wind_mph: float
    gust_mph: float
    rain_in: float
    snow_in: float


CALM = Weather(wind_mph=9.0, gust_mph=16.0, rain_in=0.0, snow_in=0.0)


def front_lon(lat: float, hours: float) -> float:
    """Longitude of the front at ``lat``, ``hours`` after the storm starts."""
    return FRONT_START_LON + FRONT_SPEED_DEG_PER_H * hours + FRONT_TILT * (lat - SNOW_NORTH_OF)


def storm_weather(lat: float, lon: float, hours: float) -> Weather:
    """The storm's weather at one place, ``hours`` after it starts (negative is before)."""
    if not STORM_LATS[0] <= lat <= STORM_LATS[1]:
        return CALM
    distance = abs(lon - front_lon(lat, hours))
    band = next((b for b in BANDS if distance < b[0]), None)
    if band is None:
        return CALM
    _, wind, rain, snow = band
    if band is BANDS[0] and GALE_LATS[0] <= lat <= GALE_LATS[1]:
        wind = GALE_WIND_MPH
    if distance < EYE_DEG and EYE_LATS[0] <= lat <= EYE_LATS[1]:
        wind = EYE_WIND_MPH
    if lat >= SNOW_NORTH_OF:
        rain = 0.0
    else:
        snow = 0.0
    return Weather(wind, round(wind * GUST_FACTOR, 1), rain, snow)


class WinterStormScenario:
    """Weather provider with the same interface as ``OpenMeteoClient``."""

    source = SOURCE
    synthetic = True

    def __init__(self, clock: Callable[[], datetime] = lambda: datetime.now(UTC)) -> None:
        self._clock = clock

    def hourly(
        self, locations: Sequence[LatLon], start: date, end: date
    ) -> dict[LatLon, HourlySeries]:
        """Hourly series (UTC, from ``start`` 00:00 to ``end`` 23:00) per location."""
        if end < start:
            raise ValueError("end date must not be before start date")
        start_s = int(datetime.combine(start, time(), UTC).timestamp())
        storm_start_s = int(self._clock().timestamp()) // HOUR_S * HOUR_S
        hours = [
            (start_s + i * HOUR_S - storm_start_s) / HOUR_S
            for i in range(((end - start).days + 1) * 24)
        ]
        result = {}
        for lat, lon in dict.fromkeys(locations):
            cells = [storm_weather(lat, lon, h) for h in hours]
            result[(lat, lon)] = HourlySeries(
                start_s=start_s,
                wind_mph=tuple(c.wind_mph for c in cells),
                gust_mph=tuple(c.gust_mph for c in cells),
                rain_in=tuple(c.rain_in for c in cells),
                snow_in=tuple(c.snow_in for c in cells),
            )
        return result
