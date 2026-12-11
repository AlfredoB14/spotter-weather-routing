import math
from datetime import UTC, datetime, timedelta
from itertools import pairwise

import pytest

from trips.domain.checkpoints import INTERVALS_MI, checkpoints, timed_checkpoints
from trips.domain.eta import Timeline
from trips.domain.geometry import Polyline
from trips.domain.route import Route


def miles_of(length: float, interval: float) -> list[float]:
    return [c.mile for c in checkpoints(length, interval)]


class TestPlacement:
    def test_intervals_offered(self) -> None:
        assert INTERVALS_MI == (10, 25, 50)

    def test_exact_multiple_ends_on_the_destination(self) -> None:
        assert miles_of(100, 25) == [0, 25, 50, 75, 100]

    def test_destination_is_added_after_the_last_multiple(self) -> None:
        assert miles_of(101, 25) == [0, 25, 50, 75, 100, 101]

    def test_route_shorter_than_the_interval(self) -> None:
        assert miles_of(7.5, 10) == [0, 7.5]

    def test_tiny_route_still_has_a_start_and_an_end(self) -> None:
        assert miles_of(1e-7, 10) == [0, 1e-7]

    def test_float_noise_does_not_add_a_second_destination(self) -> None:
        assert miles_of(100.0000000001, 25) == [0, 25, 50, 75, 100.0000000001]
        assert miles_of(0.1 * 3, 0.1) == pytest.approx([0, 0.1, 0.2, 0.3])

    def test_indices_follow_the_route(self) -> None:
        assert [c.index for c in checkpoints(60, 25)] == [0, 1, 2, 3]

    @pytest.mark.parametrize(
        ("length", "interval"),
        [(0, 10), (-5, 10), (math.nan, 10), (math.inf, 10), (100, 0), (100, -1), (100, math.nan)],
    )
    def test_rejects_invalid_input(self, length: float, interval: float) -> None:
        with pytest.raises(ValueError, match="positive"):
            checkpoints(length, interval)


class TestCoverage:
    def test_each_mile_goes_to_the_nearest_checkpoint(self) -> None:
        covered = [(c.start_mile, c.end_mile) for c in checkpoints(101, 25)]
        assert covered == [
            (0, 12.5),
            (12.5, 37.5),
            (37.5, 62.5),
            (62.5, 87.5),
            (87.5, 100.5),
            (100.5, 101),
        ]

    def test_short_route_splits_in_half(self) -> None:
        assert [c.covered_mi for c in checkpoints(7.5, 10)] == [3.75, 3.75]

    @pytest.mark.parametrize("interval", INTERVALS_MI)
    @pytest.mark.parametrize("length", [0.4, 9.99, 10, 24.9, 50.01, 333.3, 925.7, 2789.12])
    def test_covered_miles_add_up_to_the_route(self, length: float, interval: int) -> None:
        cps = checkpoints(length, interval)
        assert cps[0].start_mile == 0
        assert cps[-1].end_mile == length
        assert cps[-1].mile == length
        for a, b in pairwise(cps):
            assert a.end_mile == b.start_mile
            assert b.mile - a.mile <= interval
        assert sum(c.covered_mi for c in cps) == pytest.approx(length, rel=1e-12)
        assert len(cps) == math.floor(length / interval) + 1 + (length % interval > 0)

    def test_interior_checkpoints_cover_one_interval(self) -> None:
        cps = checkpoints(925.7, 25)
        assert all(c.covered_mi == pytest.approx(25) for c in cps[1:-2])


class TestTimedCheckpoints:
    DEPARTURE = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
    # 100 road miles due north over one degree of latitude, 2 h of driving.
    ROUTE = Route(
        source="fastest",
        path=Polyline(((40.0, -100.0), (41.0, -100.0)), (0.0, 100.0)),
        drive_s=(0.0, 7200.0),
    )

    def test_position_and_eta_of_each_checkpoint(self) -> None:
        timeline = Timeline.build(self.ROUTE, self.DEPARTURE, hos=False)
        timed = timed_checkpoints(timeline, 25)
        assert [t.checkpoint.mile for t in timed] == [0, 25, 50, 75, 100]
        assert [lat for lat, _ in (t.position for t in timed)] == pytest.approx(
            [40.0, 40.25, 40.5, 40.75, 41.0]
        )
        assert {lon for _, lon in (t.position for t in timed)} == {-100.0}
        assert [t.elapsed_s for t in timed] == pytest.approx([0, 1800, 3600, 5400, 7200])
        assert timed[2].eta == self.DEPARTURE + timedelta(hours=1)
        assert timed[-1].eta == timeline.arrival

    @pytest.mark.parametrize("interval", INTERVALS_MI)
    def test_etas_never_go_backwards(self, interval: int) -> None:
        timeline = Timeline.build(self.ROUTE, self.DEPARTURE, hos=True)
        etas = [t.eta for t in timed_checkpoints(timeline, interval)]
        assert etas == sorted(etas)
