import pytest

from trips.domain import corridor
from trips.domain.corridor import (
    CHECKPOINT_BUDGET,
    HEATMAP_BUFFER_MI,
    MAX_LOCATIONS,
    corridor_nodes,
    plan_locations,
    snap,
)
from trips.domain.geometry import Polyline, haversine_mi


def north(lat_from: float, lat_to: float, lon: float = -97.0) -> Polyline:
    return Polyline.from_points([(lat_from, lon), (lat_to, lon)])


class TestSnap:
    @pytest.mark.parametrize(
        ("cell", "expected"),
        [(0.1, (35.1, -97.5)), (0.3, (35.1, -97.5)), (0.5, (35.0, -97.5))],
    )
    def test_nearest_node(self, cell: float, expected: tuple) -> None:
        assert snap((35.14, -97.46), cell) == expected

    def test_equal_nodes_compare_equal(self) -> None:
        # 0.1 * 3 is 0.30000000000000004 before rounding.
        assert snap((0.3, 0.3), 0.1) == (0.3, 0.3)


class TestCorridorNodes:
    def test_nodes_lie_within_the_buffer(self) -> None:
        path = north(35, 37)
        nodes = corridor_nodes([path], 0.3, 30)
        assert nodes == sorted(nodes)
        assert len(nodes) == len(set(nodes))
        samples = path.resample(1.0)
        for node in nodes:
            assert min(haversine_mi(node, s) for s in samples) <= 30.5

    def test_covers_the_whole_route(self) -> None:
        path = north(35, 37)
        nodes = corridor_nodes([path], 0.3, 30)
        for point in path.resample(5.0):
            assert min(haversine_mi(node, point) for node in nodes) <= 0.3 * 69.1

    def test_overlapping_routes_share_nodes(self) -> None:
        one = corridor_nodes([north(35, 37)], 0.3, 30)
        both = corridor_nodes([north(35, 37), north(35, 37, lon=-96.95)], 0.3, 30)
        assert len(both) < 2 * len(one)


class TestPlanLocations:
    def test_short_trip_uses_the_finest_grids(self) -> None:
        path = north(35, 36)
        points = path.resample(10.0)
        plan = plan_locations(points, [path])
        assert plan.checkpoint_cell_deg == 0.1
        assert plan.heatmap_cell_deg == 0.3
        assert plan.heatmap_nodes == tuple(corridor_nodes([path], 0.3, HEATMAP_BUFFER_MI))

    def test_long_trip_stays_within_budget(self) -> None:
        # Three ~1,400 mi routes 1 degree apart, checkpoints every 10 mi.
        paths = [north(28, 48, lon) for lon in (-100.0, -99.0, -98.0)]
        points = [p for path in paths for p in path.resample(10.0)]
        plan = plan_locations(points, paths)
        checkpoint_cells = {plan.checkpoint_location(p) for p in points}
        assert plan.checkpoint_cell_deg > 0.1
        assert len(checkpoint_cells) <= CHECKPOINT_BUDGET
        assert len(plan.all_locations(points)) <= MAX_LOCATIONS

    def test_all_locations_lists_checkpoints_first_without_repeats(self) -> None:
        path = north(35, 36)
        points = path.resample(10.0)
        plan = plan_locations(points, [path])
        locations = plan.all_locations(points)
        checkpoint_cells = list(dict.fromkeys(plan.checkpoint_location(p) for p in points))
        assert locations[: len(checkpoint_cells)] == checkpoint_cells
        assert len(locations) == len(set(locations))

    def test_thins_the_heatmap_when_even_the_coarsest_grid_is_too_big(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(corridor, "MAX_LOCATIONS", 30)
        path = north(30, 45)
        points = path.resample(50.0)  # 22 checkpoint cells, leaving 8 for the heatmap
        full = corridor_nodes([path], 1.0, HEATMAP_BUFFER_MI)
        plan = plan_locations(points, [path])
        assert len(full) > 8
        assert plan.heatmap_cell_deg == 1.0
        assert 0 < len(plan.heatmap_nodes) <= 8
        assert set(plan.heatmap_nodes) <= set(full)

    def test_no_heatmap_when_checkpoints_use_the_whole_budget(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(corridor, "MAX_LOCATIONS", 20)
        path = north(30, 45)
        assert plan_locations(path.resample(50.0), [path]).heatmap_nodes == ()
