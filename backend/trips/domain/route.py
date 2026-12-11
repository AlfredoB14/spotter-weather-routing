"""A drivable route: geometry plus road miles and driving time at every point.

TomTom returns cumulative ``distanceInMeters`` and ``travelTimeInSeconds`` for
a sparse subset of polyline points (``progress``). The first and last points
are always present and the docs say values in between can be linearly
interpolated, so every missing point is filled by its straight-line distance
along the polyline between the two surrounding entries.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from functools import cached_property
from itertools import pairwise

from trips.domain.geometry import (
    METERS_PER_MILE,
    LatLon,
    NearIndex,
    Polyline,
    cumulative_mi,
    interpolate,
    shared_fraction,
)

# Two routes are the same route when more than 90% of each one lies within
# 300 m of the other. A variant that differs on less than a tenth of its length
# sees nearly the same weather, so it adds little to the comparison.
DUPLICATE_SHARED_FRACTION = 0.9
DUPLICATE_TOLERANCE_MI = 300 / METERS_PER_MILE
_SAMPLE_STEP_MI = 0.5
_INDEX_STEP_MI = DUPLICATE_TOLERANCE_MI / 2


@dataclass(frozen=True)
class ProgressPoint:
    """One ``progress`` entry: cumulative values at polyline point ``index``."""

    index: int
    meters: float
    seconds: float


@dataclass(frozen=True)
class Route:
    """A route with road miles and traffic-aware driving seconds per point.

    ``source`` says which request produced it: ``fastest``, ``alternative``,
    ``eco`` or ``shortest``.
    """

    source: str
    path: Polyline
    drive_s: tuple[float, ...]
    traffic_delay_s: float = 0.0

    def __post_init__(self) -> None:
        if len(self.drive_s) != len(self.path.points):
            raise ValueError("drive_s must have one value per point")
        if self.drive_s[0] != 0:
            raise ValueError("drive_s must start at 0")
        if any(b < a for a, b in pairwise(self.drive_s)):
            raise ValueError("drive_s must be non-decreasing")

    @classmethod
    def from_progress(
        cls,
        source: str,
        points: Sequence[LatLon],
        progress: Sequence[ProgressPoint],
        *,
        length_m: float,
        travel_s: float,
        traffic_delay_s: float = 0.0,
    ) -> Route:
        """Build a route from TomTom's points and sparse ``progress`` entries.

        Missing or partial ``progress`` falls back to the summary totals at the
        last point, which spreads time evenly over distance.
        """
        if len(points) < 2:
            raise ValueError("a route needs at least two points")
        last = len(points) - 1
        entries = {p.index: p for p in progress if 0 <= p.index <= last}
        entries.setdefault(0, ProgressPoint(0, 0.0, 0.0))
        entries.setdefault(last, ProgressPoint(last, length_m, travel_s))
        anchors = [entries[i] for i in sorted(entries)]

        geo = cumulative_mi(points)
        meters = [0.0] * len(points)
        seconds = [0.0] * len(points)
        for a, b in pairwise(anchors):
            span = geo[b.index] - geo[a.index]
            for k in range(a.index, b.index + 1):
                if span > 0:
                    f = (geo[k] - geo[a.index]) / span
                else:
                    f = (k - a.index) / (b.index - a.index)
                meters[k] = a.meters + f * (b.meters - a.meters)
                seconds[k] = a.seconds + f * (b.seconds - a.seconds)

        miles = _non_decreasing([(m - meters[0]) / METERS_PER_MILE for m in meters])
        drive = _non_decreasing([s - seconds[0] for s in seconds])
        return cls(
            source=source,
            path=Polyline(tuple(points), tuple(miles)),
            drive_s=tuple(drive),
            traffic_delay_s=traffic_delay_s,
        )

    @property
    def length_mi(self) -> float:
        return self.path.length_mi

    @property
    def drive_time_s(self) -> float:
        return self.drive_s[-1]

    def drive_s_at(self, mile: float) -> float:
        """Driving seconds from the start to ``mile`` (clamped to the route)."""
        return interpolate(self.path.miles, self.drive_s, mile)

    def mile_at_drive_s(self, seconds: float) -> float:
        """Mile reached after ``seconds`` of driving (clamped to the route)."""
        return interpolate(self.drive_s, self.path.miles, seconds)

    @cached_property
    def _samples(self) -> list[LatLon]:
        return self.path.resample(_SAMPLE_STEP_MI)

    @cached_property
    def _near_index(self) -> NearIndex:
        return NearIndex(self.path.resample(_INDEX_STEP_MI), DUPLICATE_TOLERANCE_MI)

    def overlap(self, other: Route) -> float:
        """Smaller of the two shares of each route lying near the other."""
        return min(
            shared_fraction(self._samples, other._near_index),
            shared_fraction(other._samples, self._near_index),
        )


def is_duplicate(a: Route, b: Route) -> bool:
    return a.overlap(b) > DUPLICATE_SHARED_FRACTION


def distinct_routes(candidates: Iterable[Route], limit: int = 3) -> list[Route]:
    """First ``limit`` candidates that are not duplicates of an earlier one."""
    kept: list[Route] = []
    for route in candidates:
        if len(kept) == limit:
            break
        if not any(is_duplicate(route, k) for k in kept):
            kept.append(route)
    return kept


def _non_decreasing(values: list[float]) -> list[float]:
    """Clamp float noise so a cumulative series never steps backwards."""
    out: list[float] = []
    high = -math.inf
    for v in values:
        high = max(high, v)
        out.append(high)
    return out
