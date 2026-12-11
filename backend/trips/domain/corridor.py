"""Which locations to ask the weather service about, within a call budget.

Open-Meteo counts one API call per location and allows 600 per minute and
10,000 per day per IP. One trip plan asks for at most ``MAX_LOCATIONS``:

* **Checkpoints** are snapped to a grid of ``0.1°`` (about 7 x 5 miles), so
  nearby checkpoints of different routes and intervals share one forecast.
  If they still need more than ``CHECKPOINT_BUDGET`` locations (very long
  trips), the grid gets coarser.
* **The heatmap** uses a coarser grid around the routes (nodes within
  ``HEATMAP_BUFFER_MI``), starting at ``0.3°`` and growing until it fits in
  what is left of the budget.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass

from trips.domain.geometry import EARTH_RADIUS_MI, LatLon, Polyline, haversine_mi

MAX_LOCATIONS = 400
CHECKPOINT_BUDGET = 250
CHECKPOINT_CELLS_DEG = (0.1, 0.15, 0.2, 0.25, 0.3, 0.4, 0.5)
HEATMAP_CELLS_DEG = (0.3, 0.4, 0.5, 0.6, 0.8, 1.0)
HEATMAP_BUFFER_MI = 30.0

_MILES_PER_DEG_LAT = math.radians(1) * EARTH_RADIUS_MI


def snap(point: LatLon, cell_deg: float) -> LatLon:
    """Nearest grid node, rounded so equal nodes compare equal."""
    return (
        round(round(point[0] / cell_deg) * cell_deg, 4),
        round(round(point[1] / cell_deg) * cell_deg, 4),
    )


def corridor_nodes(paths: Iterable[Polyline], cell_deg: float, buffer_mi: float) -> list[LatLon]:
    """Grid nodes within ``buffer_mi`` of any of the paths, sorted."""
    dlat = buffer_mi / _MILES_PER_DEG_LAT
    nodes: set[tuple[int, int]] = set()
    for path in paths:
        for lat, lon in path.resample(buffer_mi / 4):
            dlon = dlat / max(math.cos(math.radians(lat)), 0.01)
            for i in _indices(lat, dlat, cell_deg):
                for j in _indices(lon, dlon, cell_deg):
                    node = (i * cell_deg, j * cell_deg)
                    if (i, j) not in nodes and haversine_mi(node, (lat, lon)) <= buffer_mi:
                        nodes.add((i, j))
    return sorted(snap((i * cell_deg, j * cell_deg), cell_deg) for i, j in nodes)


def _indices(center: float, half: float, cell_deg: float) -> range:
    """Grid indices whose node lies in ``[center - half, center + half]``."""
    return range(math.ceil((center - half) / cell_deg), math.floor((center + half) / cell_deg) + 1)


@dataclass(frozen=True)
class LocationPlan:
    checkpoint_cell_deg: float
    heatmap_cell_deg: float
    heatmap_nodes: tuple[LatLon, ...]

    def checkpoint_location(self, point: LatLon) -> LatLon:
        return snap(point, self.checkpoint_cell_deg)

    def all_locations(self, checkpoint_points: Iterable[LatLon]) -> list[LatLon]:
        """Every distinct location to fetch, checkpoints first."""
        seen = dict.fromkeys(self.checkpoint_location(p) for p in checkpoint_points)
        seen.update(dict.fromkeys(self.heatmap_nodes))
        return list(seen)


def plan_locations(checkpoint_points: Sequence[LatLon], paths: Sequence[Polyline]) -> LocationPlan:
    """Pick grid sizes so checkpoints and heatmap fit in ``MAX_LOCATIONS``."""
    checkpoint_cell = CHECKPOINT_CELLS_DEG[-1]
    for cell in CHECKPOINT_CELLS_DEG:
        if len({snap(p, cell) for p in checkpoint_points}) <= CHECKPOINT_BUDGET:
            checkpoint_cell = cell
            break
    used = len({snap(p, checkpoint_cell) for p in checkpoint_points})
    budget = max(MAX_LOCATIONS - used, 0)

    nodes: list[LatLon] = []
    heatmap_cell = HEATMAP_CELLS_DEG[-1]
    for cell in HEATMAP_CELLS_DEG:
        nodes = corridor_nodes(paths, cell, HEATMAP_BUFFER_MI)
        heatmap_cell = cell
        if len(nodes) <= budget:
            break
    if len(nodes) > budget:
        # Even the coarsest grid is too big: keep an even subset.
        nodes = nodes[:: math.ceil(len(nodes) / budget)] if budget else []
    return LocationPlan(
        checkpoint_cell_deg=checkpoint_cell,
        heatmap_cell_deg=heatmap_cell,
        heatmap_nodes=tuple(nodes),
    )
