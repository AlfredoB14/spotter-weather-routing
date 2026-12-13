"""TomTom clients: truck routing and place search.

Routing asks for the fastest truck route plus two alternatives. When TomTom
returns fewer distinct routes (common on short trips), ``eco`` and
``shortest`` routes are requested in parallel and duplicates are dropped
(see ``trips.domain.route.distinct_routes``). Those extra requests are best
effort: if they fail, the routes already found are returned.

Search backs the origin and destination fields: Fuzzy Search in typeahead
mode, limited to the US and cached for a day per query.
"""

from __future__ import annotations

import hashlib
import logging
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

import httpx
from django.core.cache import caches
from django.core.cache.backends.base import BaseCache

from trips.domain.geometry import LatLon
from trips.domain.route import ProgressPoint, Route, distinct_routes
from trips.providers.errors import NoRouteFound, ProviderError, ProviderUnavailable

logger = logging.getLogger(__name__)

PROVIDER = "TomTom"
ROUTE_URL = "https://api.tomtom.com/routing/1/calculateRoute/{locations}/json"
SEARCH_URL = "https://api.tomtom.com/search/2/search/{query}.json"
SEARCH_LIMIT = 5
SEARCH_CACHE_TTL_S = 24 * 3600  # places do not move; saves the 2,500/month search quota
DEFAULT_TIMEOUT = httpx.Timeout(20.0, connect=5.0)

ROUTES_WANTED = 3
# Eco goes first: TomTom notes that ``shortest`` can time out on long routes.
FILL_ROUTE_TYPES = ("eco", "shortest")

# TomTom's vehicleWeight is the gross weight in kg. The form asks for the cargo
# only, so a typical empty Class 8 tractor-trailer is added to it.
TRUCK_TARE_LB = 33_000
KG_PER_LB = 0.45359237

_NO_ROUTE_CODES = ("NO_ROUTE_FOUND", "MAP_MATCHING_FAILURE")


def gross_weight_kg(load_lb: float) -> int:
    return round((load_lb + TRUCK_TARE_LB) * KG_PER_LB)


def depart_at(departure: datetime, now: datetime) -> str:
    """``departAt`` value: TomTom only accepts future times, so past ones become now."""
    if departure <= now + timedelta(minutes=1):
        return "now"
    return departure.astimezone(UTC).isoformat(timespec="seconds")


class TomTomRouter:
    def __init__(self, api_key: str, *, client: httpx.Client | None = None) -> None:
        if not api_key:
            raise ProviderError(PROVIDER, "the routing API key is not configured")
        self._key = api_key
        self._client = client or httpx.Client(timeout=DEFAULT_TIMEOUT)

    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        departure: datetime,
        load_lb: float,
        now: datetime | None = None,
    ) -> list[Route]:
        """Up to three distinct truck routes, the fastest first."""
        base = self._base_params(departure, load_lb, now or datetime.now(UTC))
        primary = self._fetch(
            origin,
            destination,
            {**base, "routeType": "fastest", "maxAlternatives": ROUTES_WANTED - 1},
            source="fastest",
        )
        routes = distinct_routes(primary, ROUTES_WANTED)
        if len(routes) == ROUTES_WANTED:
            return routes

        with ThreadPoolExecutor(max_workers=len(FILL_ROUTE_TYPES)) as pool:
            futures = [
                pool.submit(self._fill, origin, destination, base, route_type)
                for route_type in FILL_ROUTE_TYPES
            ]
            extra = [route for future in futures for route in future.result()]
        return distinct_routes([*routes, *extra], ROUTES_WANTED)

    def _fill(
        self, origin: LatLon, destination: LatLon, base: dict[str, Any], route_type: str
    ) -> list[Route]:
        try:
            return self._fetch(origin, destination, {**base, "routeType": route_type}, route_type)
        except ProviderError as exc:
            logger.warning("Skipping the %s route: %s", route_type, exc)
            return []

    def _base_params(self, departure: datetime, load_lb: float, now: datetime) -> dict[str, Any]:
        return {
            "key": self._key,
            "travelMode": "truck",
            "vehicleCommercial": "true",
            "vehicleWeight": gross_weight_kg(load_lb),
            "departAt": depart_at(departure, now),
            "traffic": "true",
            "routeRepresentation": "polyline",
            "extendedRouteRepresentation": ["travelTime", "distance"],
        }

    def _fetch(
        self, origin: LatLon, destination: LatLon, params: dict[str, Any], source: str
    ) -> list[Route]:
        url = ROUTE_URL.format(locations=f"{_coord(origin)}:{_coord(destination)}")
        response = _get(self._client, url, params, "routing")
        try:
            return _parse_routes(response.json(), source)
        except (ValueError, KeyError, TypeError) as exc:
            raise ProviderError(PROVIDER, "the routing service sent an unexpected answer") from exc


def _coord(point: LatLon) -> str:
    return f"{point[0]:.6f},{point[1]:.6f}"


def _get(client: httpx.Client, url: str, params: dict[str, Any], service: str) -> httpx.Response:
    """GET with network and HTTP failures mapped to provider errors.

    ``service`` ("routing" or "search") only shapes the error messages.
    """
    try:
        response = client.get(url, params=params)
    except httpx.TimeoutException as exc:
        raise ProviderUnavailable(PROVIDER, f"the {service} service timed out") from exc
    except httpx.HTTPError as exc:
        raise ProviderUnavailable(PROVIDER, f"could not reach the {service} service") from exc
    _raise_for_status(response, service)
    return response


def _raise_for_status(response: httpx.Response, service: str) -> None:
    status = response.status_code
    if status < 400:
        return
    detail = _error_detail(response)
    logger.warning("TomTom %s answered %s: %s", service, status, detail)
    if status == 429:
        raise ProviderUnavailable(PROVIDER, "rate limit reached, try again in a minute")
    if status >= 500:
        raise ProviderUnavailable(PROVIDER, f"the {service} service is unavailable")
    if status in (401, 403):
        raise ProviderError(PROVIDER, f"the {service} API key was rejected")
    if service == "routing" and any(code in detail for code in _NO_ROUTE_CODES):
        raise NoRouteFound(PROVIDER, "no truck route connects these locations")
    raise ProviderError(PROVIDER, f"the {service} request failed ({status})")


def _error_detail(response: httpx.Response) -> str:
    """Error code and message from either of TomTom's error formats."""
    try:
        body = response.json()
    except ValueError:
        return response.text[:200]
    if not isinstance(body, dict):
        return ""
    detailed = body.get("detailedError") or {}
    legacy = body.get("error") or {}
    parts = [
        detailed.get("code"),
        detailed.get("message"),
        legacy.get("description"),
        *(d.get("code") for d in detailed.get("details") or [] if isinstance(d, dict)),
    ]
    return " ".join(str(p) for p in parts if p)


def _parse_routes(payload: dict[str, Any], source: str) -> list[Route]:
    raw_routes = payload.get("routes") or []
    if not raw_routes:
        raise NoRouteFound(PROVIDER, "no truck route connects these locations")
    routes = []
    for i, raw in enumerate(raw_routes):
        points = [
            (float(p["latitude"]), float(p["longitude"]))
            for leg in raw["legs"]
            for p in leg["points"]
        ]
        progress = [
            ProgressPoint(
                int(e["pointIndex"]), float(e["distanceInMeters"]), float(e["travelTimeInSeconds"])
            )
            for e in raw.get("progress") or []
            if "distanceInMeters" in e and "travelTimeInSeconds" in e
        ]
        summary = raw["summary"]
        routes.append(
            Route.from_progress(
                source if i == 0 else "alternative",
                points,
                progress,
                length_m=float(summary["lengthInMeters"]),
                travel_s=float(summary["travelTimeInSeconds"]),
                traffic_delay_s=float(summary.get("trafficDelayInSeconds", 0)),
            )
        )
    return routes


@dataclass(frozen=True)
class PlaceMatch:
    label: str
    lat: float
    lon: float
    kind: str


class TomTomSearch:
    """Fuzzy Search for the origin and destination fields (US only)."""

    def __init__(
        self, api_key: str, *, client: httpx.Client | None = None, cache: BaseCache | None = None
    ) -> None:
        if not api_key:
            raise ProviderError(PROVIDER, "the search API key is not configured")
        self._key = api_key
        self._client = client or httpx.Client(timeout=DEFAULT_TIMEOUT)
        self._cache = cache if cache is not None else caches["default"]

    def search(self, query: str) -> list[PlaceMatch]:
        query = " ".join(query.split())
        # Hashed: queries contain spaces and symbols that some cache backends reject.
        digest = hashlib.sha256(query.lower().encode()).hexdigest()[:32]
        cache_key = f"tomtom:search:v1:{digest}"
        cached = self._cache.get(cache_key)
        if cached is not None:
            return cached
        params = {
            "key": self._key,
            "typeahead": "true",
            "countrySet": "US",
            "limit": SEARCH_LIMIT,
            "language": "en-US",
            "idxSet": "Geo,PAD,Addr,Str,POI",
        }
        url = SEARCH_URL.format(query=quote(query, safe=""))
        response = _get(self._client, url, params, "search")
        try:
            matches = [_parse_match(r) for r in response.json().get("results") or []]
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise ProviderError(PROVIDER, "the search service sent an unexpected answer") from exc
        self._cache.set(cache_key, matches, SEARCH_CACHE_TTL_S)
        return matches


def _parse_match(result: dict[str, Any]) -> PlaceMatch:
    address = result.get("address") or {}
    label = address.get("freeformAddress") or address.get("municipality") or ""
    if result.get("type") == "POI" and result.get("poi", {}).get("name"):
        label = f"{result['poi']['name']}, {label}" if label else result["poi"]["name"]
    position = result["position"]
    return PlaceMatch(
        label=label,
        lat=float(position["lat"]),
        lon=float(position["lon"]),
        kind=str(result.get("type", "")),
    )
