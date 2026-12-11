from datetime import UTC, datetime, timedelta, timezone
from itertools import pairwise

import pytest

from trips.domain.eta import (
    BREAK_DURATION_S,
    REST_DURATION_S,
    HosStop,
    StopKind,
    Timeline,
    hos_stops,
)
from trips.domain.geometry import Polyline
from trips.domain.route import Route

H = 3600.0
DEPARTURE = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
BREAK, REST = StopKind.BREAK, StopKind.REST


def steady_route(hours: float, mph: float = 50.0) -> Route:
    """A straight route driven at a constant speed."""
    miles = hours * mph
    return Route(
        source="fastest",
        path=Polyline(((40.0, -100.0), (41.0, -100.0)), (0.0, miles)),
        drive_s=(0.0, hours * H),
    )


def kinds_and_hours(stops: list[HosStop]) -> list[tuple[StopKind, float]]:
    return [(s.kind, s.drive_s / H) for s in stops]


class TestHosStops:
    @pytest.mark.parametrize(
        ("drive_hours", "expected"),
        [
            (0, []),
            (7, []),
            (8, []),  # ends exactly at the limit: no break needed
            (9, [(BREAK, 8)]),
            (11, [(BREAK, 8)]),  # ends exactly at the 11 h limit
            (12, [(BREAK, 8), (REST, 11)]),
            (19, [(BREAK, 8), (REST, 11)]),  # 8 h after the rest, still no break
            (25, [(BREAK, 8), (REST, 11), (BREAK, 19), (REST, 22)]),
        ],
    )
    def test_schedule(self, drive_hours: float, expected: list) -> None:
        assert kinds_and_hours(hos_stops(drive_hours * H)) == expected

    def test_durations(self) -> None:
        stops = hos_stops(12 * H)
        assert [s.duration_s for s in stops] == [BREAK_DURATION_S, REST_DURATION_S]
        assert BREAK_DURATION_S == 30 * 60
        assert REST_DURATION_S == 10 * H

    @pytest.mark.parametrize("bad", [-1.0, float("nan"), float("inf")])
    def test_rejects_invalid_input(self, bad: float) -> None:
        with pytest.raises(ValueError, match="non-negative"):
            hos_stops(bad)


class TestTimelineWithHos:
    # 25 h of driving at 50 mph = 1,250 mi. Stops at 400 mi (break),
    # 550 mi (rest), 950 mi (break) and 1,100 mi (rest).
    route = steady_route(25)
    timeline = Timeline.build(route, DEPARTURE, hos=True)

    def test_total_and_arrival_include_the_stops(self) -> None:
        assert self.timeline.total_s == (25 + 0.5 + 10 + 0.5 + 10) * H
        assert self.timeline.arrival == DEPARTURE + timedelta(hours=46)

    def test_eta_before_and_after_a_break(self) -> None:
        assert self.timeline.elapsed_at_mile(400) == 8 * H  # arrives, then stops
        assert self.timeline.elapsed_at_mile(450) == 9.5 * H
        assert self.timeline.eta_at_mile(0) == DEPARTURE
        assert self.timeline.eta_at_mile(1250) == self.timeline.arrival

    @pytest.mark.parametrize(
        ("elapsed_hours", "mile"),
        [
            (-1, 0),
            (0, 0),
            (8, 400),  # break starts
            (8.25, 400),  # parked
            (8.5, 400),  # break ends
            (9.5, 450),
            (11.5, 550),  # rest starts
            (20, 550),
            (21.5, 550),  # rest ends
            (22.5, 600),
            (46, 1250),
            (60, 1250),
        ],
    )
    def test_position_follows_the_stops(self, elapsed_hours: float, mile: float) -> None:
        assert self.timeline.mile_at_elapsed(elapsed_hours * H) == pytest.approx(mile)

    def test_stop_windows(self) -> None:
        windows = [
            (w.kind, w.mile, w.start_s / H, w.end_s / H) for w in self.timeline.stop_windows()
        ]
        assert windows == [
            (BREAK, pytest.approx(400), 8, 8.5),
            (REST, pytest.approx(550), 11.5, 21.5),
            (BREAK, pytest.approx(950), 29.5, 30),
            (REST, pytest.approx(1100), 33, 43),
        ]

    def test_position_table_parks_the_truck_at_each_stop(self) -> None:
        rows = self.timeline.position_table(step_s=H)
        assert rows[0] == (0, 0)
        assert rows[-1] == (pytest.approx(46 * H), pytest.approx(1250))
        assert (8 * H, pytest.approx(400)) in rows
        assert (8.5 * H, pytest.approx(400)) in rows
        assert (11.5 * H, pytest.approx(550)) in rows
        assert (21.5 * H, pytest.approx(550)) in rows
        for (e1, m1), (e2, m2) in pairwise(rows):
            assert e2 >= e1
            assert m2 >= m1

    def test_position_table_matches_mile_at_elapsed(self) -> None:
        for elapsed, mile in self.timeline.position_table(step_s=1234):
            assert self.timeline.mile_at_elapsed(elapsed) == pytest.approx(mile)

    def test_position_table_rejects_a_bad_step(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            self.timeline.position_table(step_s=0)


class TestTimelineWithoutHos:
    def test_elapsed_equals_driving_time(self) -> None:
        timeline = Timeline.build(steady_route(25), DEPARTURE, hos=False)
        assert timeline.stops == ()
        assert timeline.total_s == 25 * H
        assert timeline.elapsed_at_mile(400) == 8 * H
        assert timeline.mile_at_elapsed(9 * H) == pytest.approx(450)
        assert timeline.stop_windows() == []

    def test_short_trip_has_no_stops_with_hos_on(self) -> None:
        timeline = Timeline.build(steady_route(7), DEPARTURE, hos=True)
        assert timeline.stops == ()
        assert timeline.arrival == DEPARTURE + timedelta(hours=7)

    def test_departure_must_be_timezone_aware(self) -> None:
        with pytest.raises(ValueError, match="timezone-aware"):
            Timeline.build(steady_route(1), datetime(2026, 12, 11, 14, 0), hos=True)

    def test_eta_keeps_the_departure_time_zone(self) -> None:
        central = timezone(timedelta(hours=-6))
        departure = datetime(2026, 12, 11, 8, 0, tzinfo=central)
        eta = Timeline.build(steady_route(2), departure, hos=False).eta_at_mile(50)
        assert eta == datetime(2026, 12, 11, 9, 0, tzinfo=central)
        assert eta.utcoffset() == timedelta(hours=-6)
