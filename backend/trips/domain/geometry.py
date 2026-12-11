"""Geometry on (lat, lon) polylines, measured in miles.

Distances use the haversine formula on a spherical Earth. Its error against
the ellipsoid is under 0.5%, well below the noise of road routing.
"""

from __future__ import annotations

import math
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise

EARTH_RADIUS_MI = 3958.7613
METERS_PER_MILE = 1609.344

type LatLon = tuple[float, float]


def haversine_mi(a: LatLon, b: LatLon) -> float:
    """Great-circle distance between two points, in miles."""
    lat1, lon1 = math.radians(a[0]), math.radians(a[1])
    lat2, lon2 = math.radians(b[0]), math.radians(b[1])
    h = (
        math.sin((lat2 - lat1) / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_MI * math.asin(min(1.0, math.sqrt(h)))


def cumulative_mi(points: Sequence[LatLon]) -> list[float]:
    """Haversine distance from the first point to each point, in miles."""
    total = 0.0
    out = [0.0]
    for prev, cur in pairwise(points):
        total += haversine_mi(prev, cur)
        out.append(total)
    return out


def locate(xs: Sequence[float], x: float) -> tuple[int, float]:
    """Segment ``i`` and fraction ``f`` with ``x == xs[i] + f * (xs[i+1] - xs[i])``.

    ``xs`` must be non-decreasing with at least two values. Values outside the
    range clamp to the first or last point.
    """
    if len(xs) < 2:
        raise ValueError("need at least two values to interpolate")
    if x <= xs[0]:
        return 0, 0.0
    if x >= xs[-1]:
        return len(xs) - 2, 1.0
    i = bisect_right(xs, x) - 1
    return i, (x - xs[i]) / (xs[i + 1] - xs[i])


def interpolate(xs: Sequence[float], ys: Sequence[float], x: float) -> float:
    """Piecewise-linear ``y(x)`` over non-decreasing ``xs`` (clamped at the ends)."""
    i, f = locate(xs, x)
    return ys[i] + f * (ys[i + 1] - ys[i])


@dataclass(frozen=True)
class Polyline:
    """Points paired with the cumulative mile at each point.

    ``miles`` starts at 0 and never decreases. It can be any along-track
    measure: haversine miles (``from_points``) or road miles from a router.
    """

    points: tuple[LatLon, ...]
    miles: tuple[float, ...]

    def __post_init__(self) -> None:
        if len(self.points) < 2:
            raise ValueError("a polyline needs at least two points")
        if len(self.points) != len(self.miles):
            raise ValueError("points and miles must have the same length")
        if self.miles[0] != 0:
            raise ValueError("miles must start at 0")
        if any(b < a for a, b in pairwise(self.miles)):
            raise ValueError("miles must be non-decreasing")

    @classmethod
    def from_points(cls, points: Sequence[LatLon]) -> Polyline:
        return cls(tuple(points), tuple(cumulative_mi(points)))

    @property
    def length_mi(self) -> float:
        return self.miles[-1]

    def point_at(self, mile: float) -> LatLon:
        """Position ``mile`` miles along the line (clamped to its ends)."""
        i, f = locate(self.miles, mile)
        (lat1, lon1), (lat2, lon2) = self.points[i], self.points[i + 1]
        return lat1 + f * (lat2 - lat1), lon1 + f * (lon2 - lon1)

    def resample(self, step_mi: float) -> list[LatLon]:
        """Evenly spaced points no more than ``step_mi`` apart, both ends included."""
        if step_mi <= 0:
            raise ValueError("step must be positive")
        count = max(1, math.ceil(self.length_mi / step_mi))
        spacing = self.length_mi / count
        out: list[LatLon] = []
        i = 0
        for k in range(count + 1):
            mile = self.length_mi if k == count else k * spacing
            # Walk forward instead of bisecting: targets only increase.
            while i < len(self.miles) - 2 and self.miles[i + 1] < mile:
                i += 1
            span = self.miles[i + 1] - self.miles[i]
            f = 0.0 if span == 0 else min(1.0, max(0.0, (mile - self.miles[i]) / span))
            (lat1, lon1), (lat2, lon2) = self.points[i], self.points[i + 1]
            out.append((lat1 + f * (lat2 - lat1), lon1 + f * (lon2 - lon1)))
        return out


def simplify_indices(points: Sequence[LatLon], tolerance_mi: float) -> list[int]:
    """Indices kept by Douglas-Peucker with a tolerance in miles.

    Points are projected to a local equirectangular plane around the mean
    latitude. That bends east-west distances a little on very long routes,
    which is fine for drawing a line. The first and last points are always
    kept, and the result is in order.
    """
    n = len(points)
    if n <= 2:
        return list(range(n))
    if tolerance_mi < 0:
        raise ValueError("tolerance must not be negative")
    kx = math.cos(math.radians(sum(lat for lat, _ in points) / n))
    xy = [
        (math.radians(lon) * kx * EARTH_RADIUS_MI, math.radians(lat) * EARTH_RADIUS_MI)
        for lat, lon in points
    ]
    keep = [False] * n
    keep[0] = keep[-1] = True
    stack = [(0, n - 1)]
    while stack:
        start, end = stack.pop()
        if end - start < 2:
            continue
        index, distance = _farthest(xy, start, end)
        if distance > tolerance_mi:
            keep[index] = True
            stack.append((start, index))
            stack.append((index, end))
    return [i for i, kept in enumerate(keep) if kept]


def _farthest(xy: list[tuple[float, float]], start: int, end: int) -> tuple[int, float]:
    """Point strictly between ``start`` and ``end`` farthest from that chord."""
    ax, ay = xy[start]
    dx, dy = xy[end][0] - ax, xy[end][1] - ay
    chord2 = dx * dx + dy * dy
    best_index, best = start + 1, -1.0
    for i in range(start + 1, end):
        px, py = xy[i][0] - ax, xy[i][1] - ay
        t = 0.0 if chord2 == 0 else min(1.0, max(0.0, (px * dx + py * dy) / chord2))
        d = math.hypot(px - t * dx, py - t * dy)
        if d > best:
            best_index, best = i, d
    return best_index, best


class NearIndex:
    """Grid index answering "is any indexed point within ``radius_mi`` of q?"."""

    def __init__(self, points: Sequence[LatLon], radius_mi: float) -> None:
        if radius_mi <= 0:
            raise ValueError("radius must be positive")
        self.radius_mi = radius_mi
        # A cell is one radius tall, and one radius wide at the highest latitude
        # (plus a margin), so any match lies in the 3x3 block around the query.
        max_lat = min(89.0, max((abs(lat) for lat, _ in points), default=0.0) + 1.0)
        self._cell_lat = math.degrees(radius_mi / EARTH_RADIUS_MI)
        self._cell_lon = self._cell_lat / math.cos(math.radians(max_lat))
        self._grid: dict[tuple[int, int], list[LatLon]] = defaultdict(list)
        for p in points:
            self._grid[self._key(p)].append(p)

    def _key(self, p: LatLon) -> tuple[int, int]:
        return math.floor(p[0] / self._cell_lat), math.floor(p[1] / self._cell_lon)

    def has_near(self, q: LatLon) -> bool:
        ki, kj = self._key(q)
        for di in (-1, 0, 1):
            for dj in (-1, 0, 1):
                for p in self._grid.get((ki + di, kj + dj), ()):
                    if haversine_mi(p, q) <= self.radius_mi:
                        return True
        return False


def shared_fraction(samples: Sequence[LatLon], other: NearIndex) -> float:
    """Share of ``samples`` lying within the index radius of the other line."""
    if not samples:
        return 0.0
    return sum(other.has_near(s) for s in samples) / len(samples)
