import pytest

from trips.domain.geometry import METERS_PER_MILE, Polyline, cumulative_mi
from trips.domain.route import ProgressPoint, Route, distinct_routes, is_duplicate

HOUR = 3600.0


def straight_route(points: list, source: str = "fastest", mph: float = 60.0) -> Route:
    """Route along ``points`` at a constant speed, with no ``progress`` entries."""
    miles = cumulative_mi(points)[-1]
    return Route.from_progress(
        source, points, [], length_m=miles * METERS_PER_MILE, travel_s=miles / mph * HOUR
    )


def north(lat_from: float, lat_to: float, lon: float = -100.0, n: int = 20) -> list:
    step = (lat_to - lat_from) / (n - 1)
    return [(lat_from + k * step, lon) for k in range(n)]


class TestFromProgress:
    # Uneven spacing: the points sit at 0%, 10%, 40% and 100% of the way.
    POINTS = ((40.0, -100.0), (40.1, -100.0), (40.4, -100.0), (41.0, -100.0))
    ROAD_M = 100 * METERS_PER_MILE

    def test_interpolates_missing_points_by_distance_along_the_line(self) -> None:
        route = Route.from_progress(
            "fastest",
            self.POINTS,
            [ProgressPoint(0, 0, 0), ProgressPoint(3, self.ROAD_M, HOUR)],
            length_m=self.ROAD_M,
            travel_s=HOUR,
        )
        assert route.path.miles == pytest.approx((0, 10, 40, 100))
        assert route.drive_s == pytest.approx((0, 360, 1440, 3600))

    def test_uses_every_entry_given(self) -> None:
        # Slow first 40 miles (1 h), then 60 miles in 30 min.
        route = Route.from_progress(
            "fastest",
            self.POINTS,
            [
                ProgressPoint(0, 0, 0),
                ProgressPoint(2, 40 * METERS_PER_MILE, HOUR),
                ProgressPoint(3, self.ROAD_M, 1.5 * HOUR),
            ],
            length_m=self.ROAD_M,
            travel_s=1.5 * HOUR,
        )
        assert route.drive_s == pytest.approx((0, 900, 3600, 5400))
        assert route.drive_s_at(70) == pytest.approx(4500)
        assert route.mile_at_drive_s(4500) == pytest.approx(70)

    def test_falls_back_to_the_summary_without_progress(self) -> None:
        route = Route.from_progress(
            "fastest", self.POINTS, [], length_m=self.ROAD_M, travel_s=2 * HOUR
        )
        assert route.length_mi == pytest.approx(100)
        assert route.drive_time_s == pytest.approx(2 * HOUR)
        assert route.drive_s_at(40) == pytest.approx(0.8 * HOUR)

    def test_ignores_entries_outside_the_polyline(self) -> None:
        route = Route.from_progress(
            "fastest",
            self.POINTS,
            [ProgressPoint(-1, 5, 5), ProgressPoint(9, 1, 1)],
            length_m=self.ROAD_M,
            travel_s=HOUR,
        )
        assert route.drive_time_s == pytest.approx(HOUR)

    def test_repeated_points_split_by_index(self) -> None:
        points = ((40.0, -100.0), (40.0, -100.0), (40.0, -100.0), (41.0, -100.0))
        route = Route.from_progress(
            "fastest",
            points,
            [ProgressPoint(0, 0, 0), ProgressPoint(2, 0, 60), ProgressPoint(3, 1000, 120)],
            length_m=1000,
            travel_s=120,
        )
        assert route.drive_s == pytest.approx((0, 30, 60, 120))
        assert route.path.miles[:3] == (0, 0, 0)

    def test_float_noise_never_steps_backwards(self) -> None:
        route = Route.from_progress(
            "fastest",
            self.POINTS,
            [
                ProgressPoint(0, 0, 0),
                ProgressPoint(1, 1000.0, 50.0),
                ProgressPoint(2, 999.9999, 49.9999),
                ProgressPoint(3, 5000, 200),
            ],
            length_m=5000,
            travel_s=200,
        )
        assert route.path.miles[2] == route.path.miles[1]
        assert route.drive_s[2] == route.drive_s[1]

    @pytest.mark.parametrize(
        ("drive_s", "message"),
        [
            ((0.0,), "one value per point"),
            ((5.0, 10.0), "start at 0"),
            ((0.0, -1.0), "non-decreasing"),
        ],
    )
    def test_rejects_invalid_driving_times(self, drive_s: tuple, message: str) -> None:
        path = Polyline(((40.0, -100.0), (41.0, -100.0)), (0.0, 69.0))
        with pytest.raises(ValueError, match=message):
            Route(source="fastest", path=path, drive_s=drive_s)

    def test_needs_two_points(self) -> None:
        with pytest.raises(ValueError, match="two points"):
            Route.from_progress("fastest", [(40.0, -100.0)], [], length_m=0, travel_s=0)


class TestDuplicates:
    A = north(40, 42)

    @staticmethod
    def jog(lat_from: float, lat_to: float, east_deg: float) -> list:
        """The A line with the stretch between two latitudes moved east."""
        return [
            *north(40, lat_from, n=10),
            *north(lat_from, lat_to, lon=-100 + east_deg, n=10),
            *north(lat_to, 42, n=10),
        ]

    def test_the_same_line_is_a_duplicate(self) -> None:
        a = straight_route(self.A)
        b = straight_route(list(self.A), source="eco")
        assert a.overlap(b) == 1.0
        assert is_duplicate(a, b)

    def test_a_short_detour_is_a_duplicate(self) -> None:
        # ~2 of ~140 miles moved ~1 mi east.
        a, c = straight_route(self.A), straight_route(self.jog(41.0, 41.03, 0.02))
        assert is_duplicate(a, c)

    def test_a_long_detour_is_a_different_route(self) -> None:
        # ~28 of ~140 miles moved ~5 mi east.
        a, b = straight_route(self.A), straight_route(self.jog(40.8, 41.2, 0.1))
        assert a.overlap(b) < 0.85
        assert not is_duplicate(a, b)

    def test_overlap_is_symmetric(self) -> None:
        a, b = straight_route(self.A), straight_route(self.jog(40.8, 41.2, 0.1))
        assert a.overlap(b) == b.overlap(a)

    def test_distinct_routes_keeps_order_and_limit(self) -> None:
        a = straight_route(self.A, "fastest")
        a_again = straight_route(list(self.A), "alternative")
        b = straight_route(self.jog(40.8, 41.2, 0.1), "alternative")
        near_a = straight_route(self.jog(41.0, 41.03, 0.02), "eco")
        d = straight_route(north(40, 42, lon=-99.0), "shortest")
        e = straight_route(north(40, 42, lon=-98.0), "shortest")

        kept = distinct_routes([a, a_again, b, near_a, d, e], limit=3)

        assert kept == [a, b, d]

    def test_distinct_routes_can_return_fewer(self) -> None:
        a = straight_route(self.A)
        assert distinct_routes([a, straight_route(list(self.A))]) == [a]
