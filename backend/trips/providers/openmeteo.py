"""Open-Meteo hourly forecasts for many locations, cached per location.

Locations go out in chunks of ``CHUNK_SIZE`` (Open-Meteo accepts
comma-separated coordinates and answers with one result per location, in
order), a few chunks at a time. Results are cached for ``CACHE_TTL_S`` per
location and date range, so planning the same corridor again (another load,
interval or HOS setting) does not spend API calls.
"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import httpx
from django.core.cache import caches
from django.core.cache.backends.base import BaseCache

from trips.domain.geometry import LatLon
from trips.domain.weather_lookup import HourlySeries
from trips.providers.errors import ProviderError, ProviderUnavailable

logger = logging.getLogger(__name__)

PROVIDER = "Open-Meteo"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
HOURLY_VARIABLES = "wind_speed_10m,wind_gusts_10m,rain,showers,snowfall"
DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)
CHUNK_SIZE = 100
MAX_PARALLEL = 4
CACHE_TTL_S = 30 * 60
_CACHE_PREFIX = "openmeteo:v1"


class OpenMeteoClient:
    source = PROVIDER
    synthetic = False

    def __init__(
        self, *, client: httpx.Client | None = None, cache: BaseCache | None = None
    ) -> None:
        self._client = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
        self._cache = cache if cache is not None else caches["default"]

    def hourly(
        self, locations: Sequence[LatLon], start: date, end: date
    ) -> dict[LatLon, HourlySeries]:
        """Hourly series (UTC, from ``start`` 00:00 to ``end`` 23:00) per location."""
        if end < start:
            raise ValueError("end date must not be before start date")
        keys = {loc: _cache_key(loc, start, end) for loc in dict.fromkeys(locations)}
        cached = self._cache.get_many(list(keys.values()))
        result = {loc: cached[key] for loc, key in keys.items() if key in cached}
        missing = [loc for loc in keys if loc not in result]
        if not missing:
            return result

        chunks = [missing[i : i + CHUNK_SIZE] for i in range(0, len(missing), CHUNK_SIZE)]
        with ThreadPoolExecutor(max_workers=min(MAX_PARALLEL, len(chunks))) as pool:
            for fetched in pool.map(lambda chunk: self._fetch(chunk, start, end), chunks):
                result.update(fetched)
        self._cache.set_many({keys[loc]: result[loc] for loc in missing}, timeout=CACHE_TTL_S)
        return result

    def _fetch(
        self, locations: Sequence[LatLon], start: date, end: date
    ) -> dict[LatLon, HourlySeries]:
        params = {
            "latitude": ",".join(f"{lat:.4f}" for lat, _ in locations),
            "longitude": ",".join(f"{lon:.4f}" for _, lon in locations),
            "hourly": HOURLY_VARIABLES,
            "wind_speed_unit": "mph",
            "precipitation_unit": "inch",
            "timezone": "GMT",
            "timeformat": "unixtime",
            "start_date": start.isoformat(),
            "end_date": end.isoformat(),
        }
        try:
            response = self._client.get(FORECAST_URL, params=params)
        except httpx.TimeoutException as exc:
            raise ProviderUnavailable(PROVIDER, "the weather service timed out") from exc
        except httpx.HTTPError as exc:
            raise ProviderUnavailable(PROVIDER, "could not reach the weather service") from exc
        _raise_for_status(response)
        try:
            payload = response.json()
            items: list[Any] = payload if isinstance(payload, list) else [payload]
            if len(items) != len(locations):
                raise ValueError(f"expected {len(locations)} results, got {len(items)}")
            return {
                loc: HourlySeries.from_open_meteo(item["hourly"])
                for loc, item in zip(locations, items, strict=True)
            }
        except (ValueError, KeyError, TypeError, IndexError) as exc:
            raise ProviderError(PROVIDER, "the weather service sent an unexpected answer") from exc


def _cache_key(location: LatLon, start: date, end: date) -> str:
    return f"{_CACHE_PREFIX}:{location[0]:.4f},{location[1]:.4f}:{start}:{end}"


def _raise_for_status(response: httpx.Response) -> None:
    status = response.status_code
    if status < 400:
        return
    try:
        reason = response.json().get("reason", "")
    except (ValueError, AttributeError):
        reason = response.text[:200]
    logger.warning("Open-Meteo answered %s: %s", status, reason)
    if status == 429:
        raise ProviderUnavailable(PROVIDER, "rate limit reached, try again in a minute")
    if status >= 500:
        raise ProviderUnavailable(PROVIDER, "the weather service is unavailable")
    raise ProviderError(PROVIDER, f"the weather request failed ({status})")
