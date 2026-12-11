"""Hourly forecast values at the moment the truck passes a point.

Open-Meteo's hourly fields come in two kinds:

* ``wind_speed_10m`` is instantaneous at each timestamp, so a value at time
  ``t`` is interpolated linearly between the two hours around it.
* ``rain``, ``showers``, ``snowfall`` and ``wind_gusts_10m`` are the total (or
  maximum) over the *preceding* hour: the record stamped ``H`` covers
  ``(H - 1h, H]``. A time ``t`` therefore uses the record at ``ceil(t)``, the
  hour that contains it.

Rain is ``rain + showers`` (liquid only). Snow is ``snowfall``, which Open-Meteo
gives in inches of snow when ``precipitation_unit=inch``. A missing value
(``null`` at the edge of a forecast) counts as 0 and marks the sample as
incomplete.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime

HOUR_S = 3600
# Sums of two rounded inputs carry float noise (0.1 + 0.2): keep 3 decimals,
# finer than any threshold in the risk table.
_PRECIP_DECIMALS = 3


@dataclass(frozen=True)
class HourlySeries:
    """Hourly values for one location, starting at ``start_s`` (Unix, on the hour)."""

    start_s: int
    wind_mph: tuple[float | None, ...]
    gust_mph: tuple[float | None, ...]
    rain_in: tuple[float | None, ...]
    snow_in: tuple[float | None, ...]

    def __post_init__(self) -> None:
        n = len(self.wind_mph)
        if n == 0:
            raise ValueError("a series needs at least one hour")
        if not (len(self.gust_mph) == len(self.rain_in) == len(self.snow_in) == n):
            raise ValueError("all variables need one value per hour")
        if self.start_s % HOUR_S:
            raise ValueError("a series must start on the hour")

    @classmethod
    def from_open_meteo(cls, hourly: dict) -> HourlySeries:
        """Build from an Open-Meteo ``hourly`` block (``timeformat=unixtime``)."""
        times = hourly["time"]
        rain = [
            None if r is None and s is None else round((r or 0.0) + (s or 0.0), _PRECIP_DECIMALS)
            for r, s in zip(hourly["rain"], hourly["showers"], strict=True)
        ]
        return cls(
            start_s=int(times[0]),
            wind_mph=tuple(hourly["wind_speed_10m"]),
            gust_mph=tuple(hourly["wind_gusts_10m"]),
            rain_in=tuple(rain),
            snow_in=tuple(hourly["snowfall"]),
        )

    @property
    def hours(self) -> int:
        return len(self.wind_mph)


@dataclass(frozen=True)
class WeatherSample:
    wind_mph: float
    gust_mph: float
    rain_in_hr: float
    snow_in_hr: float
    complete: bool = True


def sample_at(series: HourlySeries, when: datetime) -> WeatherSample:
    """Conditions at ``when`` (aware datetime), clamped to the series' range."""
    offset = (when.timestamp() - series.start_s) / HOUR_S
    offset = min(max(offset, 0.0), series.hours - 1)
    low, high = math.floor(offset), math.ceil(offset)
    fraction = offset - low

    missing = False

    def value(values: Sequence[float | None], i: int) -> float:
        nonlocal missing
        v = values[i]
        if v is None:
            missing = True
            return 0.0
        return float(v)

    wind_low, wind_high = series.wind_mph[low], series.wind_mph[high]
    if wind_low is None or wind_high is None:
        # Use whichever neighbour exists rather than blending with a zero.
        known = wind_high if wind_low is None else wind_low
        wind = value((known,), 0)
        missing = True
    else:
        wind = wind_low + fraction * (wind_high - wind_low)
    return WeatherSample(
        wind_mph=wind,
        gust_mph=value(series.gust_mph, high),
        rain_in_hr=value(series.rain_in, high),
        snow_in_hr=value(series.snow_in, high),
        complete=not missing,
    )
