import math
from itertools import pairwise

import pytest

from trips.domain.geometry import (
    EARTH_RADIUS_MI,
    NearIndex,
    Polyline,
    cumulative_mi,
    haversine_mi,
    interpolate,
    locate,
    shared_fraction,
    simplify_indices,
)

MILES_PER_DEGREE = 2 * math.pi * EARTH_RADIUS_MI / 360  # ~69.09


def meridian(lat_from: float, lat_to: float, n: int, lon: float = -100.0) -> list:
    """``n`` evenly spaced points due north along one meridian."""
    step = (lat_to - lat_from) / (n - 1)
    return [(lat_from + k * step, lon) for k in range(n)]


class TestHaversine:
    def test_zero_for_the_same_point(self) -> None:
        assert haversine_mi((35.0, -97.0), (35.0, -97.0)) == 0

    def test_one_degree_of_latitude(self) -> None:
        assert haversine_mi((40.0, -100.0), (41.0, -100.0)) == pytest.approx(MILES_PER_DEGREE)

    def test_one_degree_of_longitude_shrinks_with_latitude(self) -> None:
        at_equator = haversine_mi((0.0, 0.0), (0.0, 1.0))
        at_60 = haversine_mi((60.0, 0.0), (60.0, 1.0))
        assert at_equator == pytest.approx(MILES_PER_DEGREE)
        assert at_60 == pytest.approx(MILES_PER_DEGREE / 2, rel=1e-3)

    def test_is_symmetric(self) -> None:
        a, b = (32.78, -96.80), (41.88, -87.63)
        assert haversine_mi(a, b) == pytest.approx(haversine_mi(b, a))

    def test_cumulative_distance(self) -> None:
        miles = cumulative_mi(meridian(40, 43, 4))
        assert miles == pytest.approx([k * MILES_PER_DEGREE for k in range(4)])


class TestInterpolation:
    XS = (0.0, 10.0, 10.0, 30.0)
    YS = (0.0, 100.0, 150.0, 350.0)

    @pytest.mark.parametrize(
        ("x", "expected"),
        [
            (-5.0, 0.0),  # clamped
            (0.0, 0.0),
            (5.0, 50.0),
            (10.0, 150.0),  # a repeated x takes the last value
            (20.0, 250.0),
            (30.0, 350.0),
            (99.0, 350.0),  # clamped
        ],
    )
    def test_piecewise_linear(self, x: float, expected: float) -> None:
        assert interpolate(self.XS, self.YS, x) == pytest.approx(expected)

    def test_needs_two_values(self) -> None:
        with pytest.raises(ValueError, match="two values"):
            locate([1.0], 1.0)


class TestPolyline:
    def test_from_points_measures_haversine_miles(self) -> None:
        line = Polyline.from_points(meridian(40, 42, 3))
        assert line.length_mi == pytest.approx(2 * MILES_PER_DEGREE)

    @pytest.mark.parametrize(
        ("points", "miles", "message"),
        [
            ([(0.0, 0.0)], [0.0], "at least two"),
            ([(0.0, 0.0), (1.0, 0.0)], [0.0], "same length"),
            ([(0.0, 0.0), (1.0, 0.0)], [1.0, 2.0], "start at 0"),
            ([(0.0, 0.0), (1.0, 0.0), (2.0, 0.0)], [0.0, 2.0, 1.0], "non-decreasing"),
        ],
    )
    def test_rejects_invalid_input(self, points: list, miles: list, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            Polyline(tuple(points), tuple(miles))

    def test_point_at_uses_the_given_miles(self) -> None:
        # Road miles (here 200) need not match the straight-line distance.
        line = Polyline(((40.0, -100.0), (41.0, -100.0)), (0.0, 200.0))
        assert line.point_at(50.0) == pytest.approx((40.25, -100.0))
        assert line.point_at(-1.0) == (40.0, -100.0)
        assert line.point_at(250.0) == (41.0, -100.0)

    def test_point_at_skips_repeated_points(self) -> None:
        line = Polyline(((0.0, 0.0), (0.0, 0.0), (1.0, 0.0)), (0.0, 0.0, 10.0))
        assert line.point_at(5.0) == pytest.approx((0.5, 0.0))

    def test_resample_spacing_and_ends(self) -> None:
        line = Polyline.from_points(meridian(40, 41, 7))
        samples = line.resample(10.0)
        gaps = [haversine_mi(a, b) for a, b in pairwise(samples)]
        assert samples[0] == pytest.approx((40.0, -100.0))
        assert samples[-1] == pytest.approx((41.0, -100.0))
        assert len(samples) == math.ceil(MILES_PER_DEGREE / 10) + 1
        assert max(gaps) <= 10.0
        assert max(gaps) - min(gaps) == pytest.approx(0, abs=1e-6)

    def test_resample_rejects_a_bad_step(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            Polyline.from_points(meridian(40, 41, 2)).resample(0)


class TestSimplify:
    def test_drops_collinear_points(self) -> None:
        assert simplify_indices(meridian(40, 42, 50), tolerance_mi=0.01) == [0, 49]

    def test_keeps_a_corner_larger_than_the_tolerance(self) -> None:
        # North one degree, then east one degree: the corner must stay.
        points = [*meridian(40, 41, 10), *[(41.0, -100.0 + k / 9) for k in range(1, 10)]]
        assert simplify_indices(points, tolerance_mi=0.5) == [0, 9, 18]

    def test_drops_wiggles_smaller_than_the_tolerance(self) -> None:
        # ~0.05 mi side steps along a 69 mi line.
        points = [(40 + k / 100, -100 + (0.001 if k % 2 else 0)) for k in range(101)]
        assert simplify_indices(points, tolerance_mi=0.1) == [0, 100]
        assert len(simplify_indices(points, tolerance_mi=0.01)) == 101

    def test_rejects_a_negative_tolerance(self) -> None:
        with pytest.raises(ValueError, match="negative"):
            simplify_indices(meridian(40, 41, 3), -1)

    def test_short_inputs_are_returned_whole(self) -> None:
        assert simplify_indices([(0.0, 0.0), (1.0, 1.0)], 1.0) == [0, 1]


class TestSharedFraction:
    def test_identical_lines_share_everything(self) -> None:
        line = Polyline.from_points(meridian(40, 41, 30))
        assert shared_fraction(line.resample(1.0), NearIndex(line.resample(0.1), 0.2)) == 1.0

    def test_parallel_lines_farther_than_the_radius_share_nothing(self) -> None:
        a = Polyline.from_points(meridian(40, 41, 30, lon=-100.0))
        b = Polyline.from_points(meridian(40, 41, 30, lon=-99.98))  # ~1 mi east
        assert shared_fraction(a.resample(1.0), NearIndex(b.resample(0.1), 0.2)) == 0.0

    def test_partial_overlap(self) -> None:
        a = Polyline.from_points(meridian(40, 42, 30))
        b = Polyline.from_points(meridian(40, 41, 30))  # covers a's first half
        fraction = shared_fraction(a.resample(1.0), NearIndex(b.resample(0.1), 0.2))
        assert fraction == pytest.approx(0.5, abs=0.02)

    def test_radius_works_far_north(self) -> None:
        # At 65 N a degree of longitude is ~29 mi; the grid must still find a
        # neighbour 0.15 mi east.
        a = [(65.0, -150.0)]
        b = NearIndex([(65.0, -150.0 + 0.15 / 29.2)], 0.2)
        assert shared_fraction(a, b) == 1.0

    def test_radius_must_be_positive(self) -> None:
        with pytest.raises(ValueError, match="positive"):
            NearIndex([(0.0, 0.0)], 0)

    def test_empty_samples(self) -> None:
        assert shared_fraction([], NearIndex([(0.0, 0.0)], 1.0)) == 0.0
