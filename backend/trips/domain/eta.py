"""When the truck reaches each mile, with optional Hours of Service stops.

TomTom gives traffic-aware *driving* time to every point (see ``route.py``).
With HOS on, driving time becomes elapsed time by inserting the stops a
property-carrying driver must take (simplified FMCSA rules):

* a 30-minute break once 8 hours have been driven since the last break or rest;
* a 10-hour rest once 11 hours have been driven since the last rest, which
  also resets the 8-hour break clock.

The 14-hour on-duty window and the 70-hour/8-day limit are left out: they
need the driver's prior duty history, which the trip form does not collect.
A stop is only scheduled if driving continues after it, so a trip of exactly
8 hours has no break. While stopped the truck does not move.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import StrEnum

from trips.domain.route import Route

BREAK_AFTER_S = 8 * 3600
BREAK_DURATION_S = 30 * 60
REST_AFTER_S = 11 * 3600
REST_DURATION_S = 10 * 3600


class StopKind(StrEnum):
    BREAK = "break"
    REST = "rest"


@dataclass(frozen=True)
class HosStop:
    kind: StopKind
    drive_s: float  # driving time completed when the stop starts
    duration_s: float


def hos_stops(total_drive_s: float) -> list[HosStop]:
    """Stops needed to drive ``total_drive_s`` seconds, in order."""
    if not math.isfinite(total_drive_s) or total_drive_s < 0:
        raise ValueError("driving time must be a non-negative number of seconds")
    stops: list[HosStop] = []
    clock = since_break = since_rest = 0.0
    while True:
        step = min(BREAK_AFTER_S - since_break, REST_AFTER_S - since_rest)
        if clock + step >= total_drive_s:
            return stops
        clock += step
        since_break += step
        since_rest += step
        if since_rest >= REST_AFTER_S:
            stops.append(HosStop(StopKind.REST, clock, REST_DURATION_S))
            since_break = since_rest = 0.0
        else:
            stops.append(HosStop(StopKind.BREAK, clock, BREAK_DURATION_S))
            since_break = 0.0


@dataclass(frozen=True)
class StopWindow:
    """A stop placed on the route and the clock."""

    kind: StopKind
    mile: float
    start_s: float  # elapsed seconds since departure
    end_s: float


@dataclass(frozen=True)
class Timeline:
    """Elapsed time along one route from a given departure."""

    route: Route
    departure: datetime
    stops: tuple[HosStop, ...]

    @classmethod
    def build(cls, route: Route, departure: datetime, *, hos: bool) -> Timeline:
        if departure.tzinfo is None or departure.utcoffset() is None:
            raise ValueError("departure must be timezone-aware")
        stops = tuple(hos_stops(route.drive_time_s)) if hos else ()
        return cls(route=route, departure=departure, stops=stops)

    @property
    def total_s(self) -> float:
        """Elapsed seconds from departure to arrival, stops included."""
        return self.route.drive_time_s + sum(s.duration_s for s in self.stops)

    @property
    def arrival(self) -> datetime:
        return self.departure + timedelta(seconds=self.total_s)

    def elapsed_at_drive_s(self, drive_s: float) -> float:
        """Elapsed seconds when ``drive_s`` of driving is done.

        A stop that starts exactly at ``drive_s`` is not counted yet: the
        truck has just arrived there.
        """
        return drive_s + sum(s.duration_s for s in self.stops if s.drive_s < drive_s)

    def elapsed_at_mile(self, mile: float) -> float:
        return self.elapsed_at_drive_s(self.route.drive_s_at(mile))

    def eta_at_mile(self, mile: float) -> datetime:
        return self.departure + timedelta(seconds=self.elapsed_at_mile(mile))

    def mile_at_elapsed(self, elapsed_s: float) -> float:
        """Where the truck is ``elapsed_s`` seconds after departure (clamped)."""
        return self.route.mile_at_drive_s(self._drive_at_elapsed(elapsed_s))

    def _drive_at_elapsed(self, elapsed_s: float) -> float:
        paused = 0.0
        for stop in self.stops:
            start = stop.drive_s + paused
            if elapsed_s < start:
                break
            if elapsed_s < start + stop.duration_s:
                return stop.drive_s
            paused += stop.duration_s
        return min(max(elapsed_s - paused, 0.0), self.route.drive_time_s)

    def stop_windows(self) -> list[StopWindow]:
        windows = []
        paused = 0.0
        for stop in self.stops:
            start = stop.drive_s + paused
            windows.append(
                StopWindow(
                    kind=stop.kind,
                    mile=self.route.mile_at_drive_s(stop.drive_s),
                    start_s=start,
                    end_s=start + stop.duration_s,
                )
            )
            paused += stop.duration_s
        return windows

    def position_table(self, step_s: float = 300.0) -> list[tuple[float, float]]:
        """``(elapsed_s, mile)`` pairs for moving the truck on the map.

        Rows come every ``step_s`` of driving, plus both ends of every stop
        (two rows with the same mile) and the arrival. Between rows the client
        can interpolate linearly; the error is a fraction of ``step_s``.
        """
        if step_s <= 0:
            raise ValueError("step must be positive")
        total = self.route.drive_time_s
        drive_points = {k * step_s for k in range(math.floor(total / step_s) + 1)}
        drive_points |= {s.drive_s for s in self.stops}
        drive_points.add(total)
        durations: dict[float, float] = {}
        for stop in self.stops:
            durations[stop.drive_s] = durations.get(stop.drive_s, 0.0) + stop.duration_s

        rows: list[tuple[float, float]] = []
        for drive_s in sorted(drive_points):
            elapsed = self.elapsed_at_drive_s(drive_s)
            mile = self.route.mile_at_drive_s(drive_s)
            rows.append((elapsed, mile))
            if drive_s in durations:
                rows.append((elapsed + durations[drive_s], mile))
        return rows
