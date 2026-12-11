"""Weather checkpoints every N miles along a route.

A checkpoint sits at mile 0 and at every multiple of the interval, and the
destination always gets one. Each mile of road belongs to its nearest
checkpoint: a checkpoint covers from the midpoint with the previous one to the
midpoint with the next (the ends cover up to the route's start and end). The
covered miles therefore add up to the route length, which is what the
mile-weighted risk metrics need.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime
from itertools import pairwise

from trips.domain.eta import Timeline
from trips.domain.geometry import LatLon

INTERVALS_MI = (10, 25, 50)

# A destination closer than this to the last multiple replaces it instead of
# adding a second checkpoint on top (float noise such as 100.0000000001 mi).
_SNAP_MI = 1e-6


@dataclass(frozen=True)
class Checkpoint:
    index: int
    mile: float
    start_mile: float
    end_mile: float

    @property
    def covered_mi(self) -> float:
        return self.end_mile - self.start_mile


def checkpoints(length_mi: float, interval_mi: float) -> list[Checkpoint]:
    """Checkpoints at 0, k, 2k, ... and the destination, with covered miles."""
    if not math.isfinite(length_mi) or length_mi <= 0:
        raise ValueError("route length must be a positive number of miles")
    if not math.isfinite(interval_mi) or interval_mi <= 0:
        raise ValueError("interval must be a positive number of miles")

    count = math.floor(length_mi / interval_mi)
    miles = [k * interval_mi for k in range(count + 1)]
    if length_mi - miles[-1] > _SNAP_MI:
        miles.append(length_mi)
    else:
        miles[-1] = length_mi
    if len(miles) == 1:  # a route shorter than the snap distance
        miles = [0.0, length_mi]

    bounds = [0.0, *((a + b) / 2 for a, b in pairwise(miles)), length_mi]
    return [
        Checkpoint(index=i, mile=mile, start_mile=bounds[i], end_mile=bounds[i + 1])
        for i, mile in enumerate(miles)
    ]


@dataclass(frozen=True)
class TimedCheckpoint:
    """A checkpoint placed on a route, with when the truck gets there."""

    checkpoint: Checkpoint
    position: LatLon
    elapsed_s: float
    eta: datetime


def timed_checkpoints(timeline: Timeline, interval_mi: float) -> list[TimedCheckpoint]:
    """Checkpoints along ``timeline.route`` with their position and ETA."""
    route = timeline.route
    return [
        TimedCheckpoint(
            checkpoint=cp,
            position=route.path.point_at(cp.mile),
            elapsed_s=timeline.elapsed_at_mile(cp.mile),
            eta=timeline.eta_at_mile(cp.mile),
        )
        for cp in checkpoints(route.length_mi, interval_mi)
    ]
