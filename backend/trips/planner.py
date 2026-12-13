"""Plan a trip: routes, timelines, weather at every checkpoint, ranking, heatmap.

This is the one place that talks to both providers. Everything it computes
comes from the pure functions in ``trips.domain``; this module only wires
them together and shapes the JSON the frontend draws.

All three checkpoint intervals (10, 25 and 50 mi) are computed in one go, so
switching the interval in the UI needs no new request. The heatmap has one
risk index per point for every hour from departure to departure + 48 h, so
moving the time slider needs no request either.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from typing import Any, Protocol

from trips.domain.checkpoints import INTERVALS_MI, TimedCheckpoint, timed_checkpoints
from trips.domain.corridor import LocationPlan, plan_locations
from trips.domain.eta import StopWindow, Timeline
from trips.domain.geometry import LatLon, simplify_indices
from trips.domain.recommend import (
    CheckpointRisk,
    Recommendation,
    RouteMetrics,
    recommend,
    route_metrics,
)
from trips.domain.risk import Assessment, Conditions, RiskLevel, assess
from trips.domain.route import Route
from trips.domain.weather_lookup import HourlySeries, WeatherSample, sample_at
from trips.providers.tomtom import TRUCK_TARE_LB

ROUTE_IDS = "ABC"
DEFAULT_INTERVAL_MI = 25
HEATMAP_HOURS = 48
FEDERAL_GROSS_LIMIT_LB = 80_000
GEOMETRY_TOLERANCE_MI = 0.02  # ~30 m: invisible at the zoom levels the map uses
TIMELINE_STEP_S = 300


class RoutingProvider(Protocol):
    def routes(
        self,
        origin: LatLon,
        destination: LatLon,
        *,
        departure: datetime,
        load_lb: float,
        now: datetime | None = None,
    ) -> list[Route]: ...


class WeatherProvider(Protocol):
    source: str
    """Name shown with the plan, e.g. ``"Open-Meteo"``."""
    synthetic: bool
    """True for made-up demo weather rather than a forecast."""

    def hourly(
        self, locations: Sequence[LatLon], start: date, end: date
    ) -> dict[LatLon, HourlySeries]: ...


@dataclass(frozen=True)
class Place:
    lat: float
    lon: float
    label: str = ""

    @property
    def point(self) -> LatLon:
        return (self.lat, self.lon)


@dataclass(frozen=True)
class TripRequest:
    origin: Place
    destination: Place
    departure: datetime
    load_lb: float
    hos: bool = True


@dataclass(frozen=True)
class AssessedCheckpoint:
    timed: TimedCheckpoint
    weather: WeatherSample
    assessment: Assessment

    @property
    def risk(self) -> CheckpointRisk:
        cp = self.timed.checkpoint
        return CheckpointRisk(cp.mile, cp.covered_mi, self.assessment.level)


def plan_trip(
    trip: TripRequest,
    *,
    router: RoutingProvider,
    weather: WeatherProvider,
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(UTC)
    routes = router.routes(
        trip.origin.point,
        trip.destination.point,
        departure=trip.departure,
        load_lb=trip.load_lb,
        now=now,
    )
    ids = ROUTE_IDS[: len(routes)]
    timelines = {
        rid: Timeline.build(route, trip.departure, hos=trip.hos)
        for rid, route in zip(ids, routes, strict=False)
    }
    timed = {
        rid: {k: timed_checkpoints(tl, k) for k in INTERVALS_MI} for rid, tl in timelines.items()
    }

    points = [t.position for per in timed.values() for cps in per.values() for t in cps]
    locations = plan_locations(points, [r.path for r in routes])
    fetch = locations.all_locations(points)
    start, end = _weather_window(trip.departure, [tl.arrival for tl in timelines.values()])
    series = weather.hourly(fetch, start, end)

    assessed: dict[str, dict[int, list[AssessedCheckpoint]]] = {}
    metrics: dict[str, dict[int, RouteMetrics]] = {}
    for rid, per in timed.items():
        timeline = timelines[rid]
        assessed[rid], metrics[rid] = {}, {}
        for k, cps in per.items():
            assessed[rid][k] = [
                _assess(t, series[locations.checkpoint_location(t.position)], trip.load_lb)
                for t in cps
            ]
            metrics[rid][k] = route_metrics(
                [a.risk for a in assessed[rid][k]],
                length_mi=timeline.route.length_mi,
                total_time_s=timeline.total_s,
            )
    recommendations = {k: recommend({rid: metrics[rid][k] for rid in ids}) for k in INTERVALS_MI}

    return {
        "trip": _trip_json(trip),
        "intervals": list(INTERVALS_MI),
        "default_interval": DEFAULT_INTERVAL_MI,
        "routes": [_route_json(rid, timelines[rid], assessed[rid], metrics[rid]) for rid in ids],
        "recommendation": {str(k): _recommendation_json(r) for k, r in recommendations.items()},
        "heatmap": _heatmap_json(trip, locations, series),
        "weather": {
            "source": weather.source,
            "synthetic": weather.synthetic,
            "locations": len(fetch),
            "checkpoint_cell_deg": locations.checkpoint_cell_deg,
        },
        "notes": _notes(trip, len(routes), locations, assessed),
    }


def _weather_window(departure: datetime, arrivals: Sequence[datetime]) -> tuple[date, date]:
    """UTC days covering the heatmap (48 h) and every arrival, with an hour to spare."""
    first = departure - timedelta(hours=1)
    last = max([departure + timedelta(hours=HEATMAP_HOURS), *arrivals]) + timedelta(hours=1)
    return first.astimezone(UTC).date(), last.astimezone(UTC).date()


def _assess(timed: TimedCheckpoint, series: HourlySeries, load_lb: float) -> AssessedCheckpoint:
    sample = sample_at(series, timed.eta)
    conditions = Conditions(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr)
    return AssessedCheckpoint(timed, sample, assess(conditions, load_lb))


def _iso(moment: datetime) -> str:
    return moment.astimezone(UTC).isoformat(timespec="seconds").replace("+00:00", "Z")


def _trip_json(trip: TripRequest) -> dict[str, Any]:
    gross = trip.load_lb + TRUCK_TARE_LB
    return {
        "origin": {"lat": trip.origin.lat, "lon": trip.origin.lon, "label": trip.origin.label},
        "destination": {
            "lat": trip.destination.lat,
            "lon": trip.destination.lon,
            "label": trip.destination.label,
        },
        "departure_at": _iso(trip.departure),
        "load_lb": trip.load_lb,
        "gross_weight_lb": gross,
        "over_gross_limit": gross > FEDERAL_GROSS_LIMIT_LB,
        "hos": trip.hos,
    }


def _route_json(
    rid: str,
    timeline: Timeline,
    assessed: dict[int, list[AssessedCheckpoint]],
    metrics: dict[int, RouteMetrics],
) -> dict[str, Any]:
    route = timeline.route
    keep = simplify_indices(route.path.points, GEOMETRY_TOLERANCE_MI)
    return {
        "id": rid,
        "source": route.source,
        "length_mi": round(route.length_mi, 1),
        "drive_time_s": round(route.drive_time_s),
        "total_time_s": round(timeline.total_s),
        "traffic_delay_s": round(route.traffic_delay_s),
        "departure_at": _iso(timeline.departure),
        "arrival_at": _iso(timeline.arrival),
        "geometry": {
            "type": "LineString",
            "coordinates": [
                [round(route.path.points[i][1], 5), round(route.path.points[i][0], 5)] for i in keep
            ],
        },
        "geometry_miles": [round(route.path.miles[i], 3) for i in keep],
        "hos_stops": [_stop_json(timeline, w) for w in timeline.stop_windows()],
        "timeline": [
            [round(elapsed), round(mile, 3)]
            for elapsed, mile in timeline.position_table(TIMELINE_STEP_S)
        ],
        "checkpoints": {str(k): [_checkpoint_json(a) for a in cps] for k, cps in assessed.items()},
        "metrics": {str(k): _metrics_json(metrics[k], assessed[k]) for k in assessed},
    }


def _stop_json(timeline: Timeline, window: StopWindow) -> dict[str, Any]:
    lat, lon = timeline.route.path.point_at(window.mile)
    return {
        "kind": str(window.kind),
        "mile": round(window.mile, 2),
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "start_s": round(window.start_s),
        "end_s": round(window.end_s),
        "start_at": _iso(timeline.departure + timedelta(seconds=window.start_s)),
        "end_at": _iso(timeline.departure + timedelta(seconds=window.end_s)),
    }


def _checkpoint_json(a: AssessedCheckpoint) -> dict[str, Any]:
    cp, (lat, lon) = a.timed.checkpoint, a.timed.position
    return {
        "mile": round(cp.mile, 2),
        "start_mile": round(cp.start_mile, 3),
        "end_mile": round(cp.end_mile, 3),
        "covered_mi": round(cp.covered_mi, 3),
        "lat": round(lat, 5),
        "lon": round(lon, 5),
        "eta": _iso(a.timed.eta),
        "elapsed_s": round(a.timed.elapsed_s),
        "level": a.assessment.level.code,
        "risk_index": round(a.assessment.index, 2),
        "reasons": list(a.assessment.reasons),
        "wind_mph": round(a.weather.wind_mph, 2),
        "gust_mph": round(a.weather.gust_mph, 2),
        "rain_in_hr": round(a.weather.rain_in_hr, 3),
        "snow_in_hr": round(a.weather.snow_in_hr, 3),
        "weather_complete": a.weather.complete,
    }


def _metrics_json(metrics: RouteMetrics, assessed: list[AssessedCheckpoint]) -> dict[str, Any]:
    first = next((a for a in assessed if a.assessment.level is RiskLevel.NO_TRAVEL), None)
    return {
        "miles_by_level": {level.code: mi for level, mi in metrics.miles_by_level.items()},
        "avg_risk": metrics.avg_risk,
        "max_level": metrics.max_level.code,
        "first_no_travel": None
        if first is None
        else {
            "mile": round(first.timed.checkpoint.mile, 2),
            "eta": _iso(first.timed.eta),
            "reasons": list(first.assessment.reasons),
        },
    }


def _recommendation_json(rec: Recommendation) -> dict[str, Any]:
    return {
        "route_id": rec.route_id,
        "best_available_id": rec.best_available_id,
        "ranking": list(rec.ranking),
        "all_no_travel": rec.all_no_travel,
        "decided_by": rec.decided_by,
        "explanation": list(rec.explanation),
    }


def _heatmap_json(
    trip: TripRequest, locations: LocationPlan, series: dict[LatLon, HourlySeries]
) -> dict[str, Any]:
    """Risk index (0-4) per grid node for each hour from departure, as GeoJSON.

    Properties are flat (``h0`` ... ``h48``) because map style expressions
    read them by name; GeoJSON arrays are not usable there.
    """
    hours = [trip.departure + timedelta(hours=h) for h in range(HEATMAP_HOURS + 1)]
    features = []
    for lat, lon in locations.heatmap_nodes:
        node_series = series[(lat, lon)]
        properties = {}
        for h, moment in enumerate(hours):
            sample = sample_at(node_series, moment)
            conditions = Conditions(sample.wind_mph, sample.rain_in_hr, sample.snow_in_hr)
            properties[f"h{h}"] = round(assess(conditions, trip.load_lb).index, 2)
        features.append(
            {
                "type": "Feature",
                "geometry": {"type": "Point", "coordinates": [lon, lat]},
                "properties": properties,
            }
        )
    return {
        "start_at": _iso(trip.departure),
        "hours": HEATMAP_HOURS,
        "cell_deg": locations.heatmap_cell_deg,
        "points": {"type": "FeatureCollection", "features": features},
    }


def _notes(
    trip: TripRequest,
    route_count: int,
    locations: LocationPlan,
    assessed: dict[str, dict[int, list[AssessedCheckpoint]]],
) -> list[str]:
    notes = []
    if route_count < len(ROUTE_IDS):
        plural = "route" if route_count == 1 else "routes"
        notes.append(f"Only {route_count} distinct {plural} found for this trip.")
    gross = trip.load_lb + TRUCK_TARE_LB
    if gross > FEDERAL_GROSS_LIMIT_LB:
        notes.append(
            f"Gross weight is about {gross:,.0f} lb (cargo plus a {TRUCK_TARE_LB:,} lb "
            f"empty truck), above the {FEDERAL_GROSS_LIMIT_LB:,} lb federal limit "
            "without a permit."
        )
    if locations.checkpoint_cell_deg > 0.1:
        notes.append(
            f"Long trip: checkpoint weather uses a {locations.checkpoint_cell_deg}° grid "
            "to stay within the weather service's limits."
        )
    incomplete = any(
        not a.weather.complete for per in assessed.values() for cps in per.values() for a in cps
    )
    if incomplete:
        notes.append(
            "Some forecast values were missing and were counted as no wind or precipitation."
        )
    return notes
