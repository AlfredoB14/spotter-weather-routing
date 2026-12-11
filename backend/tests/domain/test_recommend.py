import pytest

from trips.domain.recommend import CheckpointRisk, RouteMetrics, recommend, route_metrics
from trips.domain.risk import RiskLevel

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)
H = 3600.0


def metrics(
    *,
    no_travel: float = 0,
    severe: float = 0,
    high: float = 0,
    moderate: float = 0,
    length: float = 100,
    hours: float = 2,
    avg: float | None = None,
    first_block: float | None = None,
) -> RouteMetrics:
    low = length - no_travel - severe - high - moderate
    miles = {LOW: low, MODERATE: moderate, HIGH: high, SEVERE: severe, NO_TRAVEL: no_travel}
    weighted = sum(int(level) * mi for level, mi in miles.items())
    worst = max((level for level, mi in miles.items() if mi > 0), default=LOW)
    return RouteMetrics(
        length_mi=length,
        total_time_s=hours * H,
        miles_by_level=miles,
        avg_risk=round(weighted / length, 2) if avg is None else avg,
        max_level=worst,
        first_no_travel_mile=first_block,
    )


class TestRouteMetrics:
    def test_miles_per_level_add_up_to_the_length(self) -> None:
        cps = [
            CheckpointRisk(0, 12.5, LOW),
            CheckpointRisk(25, 25, MODERATE),
            CheckpointRisk(50, 25, SEVERE),
            CheckpointRisk(75, 25, NO_TRAVEL),
            CheckpointRisk(100, 12.5, NO_TRAVEL),
        ]
        m = route_metrics(cps, length_mi=100, total_time_s=7200)
        assert m.miles_by_level == {LOW: 12.5, MODERATE: 25, HIGH: 0, SEVERE: 25, NO_TRAVEL: 37.5}
        assert sum(m.miles_by_level.values()) == 100
        assert m.avg_risk == pytest.approx((25 * 1 + 25 * 3 + 37.5 * 4) / 100)
        assert m.max_level is NO_TRAVEL
        assert m.first_no_travel_mile == 75

    def test_rounds_so_float_noise_cannot_decide(self) -> None:
        cps = [CheckpointRisk(m, 0.1, HIGH) for m in range(3)]  # 0.1 * 3 = 0.30000000000000004
        m = route_metrics(cps, length_mi=0.3, total_time_s=60)
        assert m.high_mi == 0.3
        assert m.avg_risk == 2.0
        assert m.first_no_travel_mile is None

    def test_rejects_empty_or_zero_length(self) -> None:
        with pytest.raises(ValueError, match="checkpoint"):
            route_metrics([], length_mi=10, total_time_s=1)
        with pytest.raises(ValueError, match="positive"):
            route_metrics([CheckpointRisk(0, 0, LOW)], length_mi=0, total_time_s=1)


class TestRanking:
    @pytest.mark.parametrize(
        ("a", "b", "decided_by"),
        [
            # Each criterion only matters when everything before it ties.
            (metrics(no_travel=0, severe=50), metrics(no_travel=1), "no_travel_miles"),
            (metrics(severe=1, high=60), metrics(severe=2), "severe_miles"),
            (metrics(high=5, moderate=90), metrics(high=6), "high_miles"),
            (metrics(moderate=10, hours=9), metrics(moderate=20, hours=1), "avg_risk"),
            (metrics(hours=2), metrics(hours=3), "total_time"),
        ],
    )
    def test_lexicographic_order(self, a: RouteMetrics, b: RouteMetrics, decided_by: str) -> None:
        for routes in ({"A": a, "B": b}, {"B": b, "A": a}):
            rec = recommend(routes)
            assert rec.route_id == "A"
            assert rec.ranking == ("A", "B")
            assert rec.decided_by == decided_by

    def test_rounded_values_tie_and_time_decides(self) -> None:
        # 10.04 and 10.0 Severe miles both round to 10.0, so time decides.
        def route(severe_mi: float, hours: float) -> RouteMetrics:
            cps = [CheckpointRisk(0, 100 - severe_mi, LOW), CheckpointRisk(50, severe_mi, SEVERE)]
            return route_metrics(cps, length_mi=100, total_time_s=hours * H)

        rec = recommend({"A": route(10.04, hours=3), "B": route(10.0, hours=2)})
        assert rec.route_id == "B"
        assert rec.decided_by == "total_time"

    def test_full_tie_keeps_the_router_order(self) -> None:
        rec = recommend({"B": metrics(), "A": metrics()})
        assert rec.route_id == "B"
        assert rec.decided_by == "tie"
        assert (
            rec.explanation[0]
            == "Ties with Route A on every criterion; listed first by the router."
        )

    def test_needs_a_route(self) -> None:
        with pytest.raises(ValueError, match="at least one"):
            recommend({})


class TestNoTravel:
    def test_no_route_is_recommended_when_all_have_no_travel(self) -> None:
        rec = recommend(
            {
                "A": metrics(no_travel=30, hours=2, first_block=40),
                "B": metrics(no_travel=12.5, hours=3, first_block=212.4),
                "C": metrics(no_travel=50, hours=1),
            }
        )
        assert rec.route_id is None
        assert rec.all_no_travel
        assert rec.best_available_id == "B"
        assert rec.ranking == ("B", "A", "C")
        assert rec.explanation == (
            "Every route crosses No Travel conditions, so no route is recommended.",
            "Least bad: Route B, with 12.5 mi of No Travel. The first one is at mile 212.",
            "Consider a later departure or waiting for conditions to improve.",
        )

    def test_one_clean_route_wins_even_if_much_slower(self) -> None:
        rec = recommend(
            {"A": metrics(no_travel=0.1, hours=10), "B": metrics(severe=99.9, hours=30)}
        )
        assert rec.route_id == "B"
        assert not rec.all_no_travel

    def test_single_route_with_no_travel(self) -> None:
        rec = recommend({"A": metrics(no_travel=5)})
        assert rec.route_id is None
        assert rec.explanation[0].startswith("The only route crosses")
        assert "The first one" not in rec.explanation[1]


class TestExplanation:
    def test_wins_on_severe_and_is_also_fastest(self) -> None:
        rec = recommend({"A": metrics(severe=0, hours=2), "B": metrics(severe=38.2, hours=2.5)})
        assert rec.explanation == (
            "Fewest Severe miles: 0 vs 38.2 on Route B (same No Travel miles).",
            "It is also the fastest route.",
            "Worst conditions on the way: Low.",
        )

    def test_slower_route_explains_the_trade_off(self) -> None:
        rec = recommend(
            {
                "A": metrics(severe=38.2, hours=2),  # fastest
                "B": metrics(moderate=30, hours=2 + 22 / 60),
                "C": metrics(severe=50, hours=3),
            }
        )
        assert rec.route_id == "B"
        assert rec.explanation == (
            "Fewest Severe miles: 0 vs 38.2 on Route A (same No Travel miles).",
            "22 min slower than the fastest route (Route A), but avoids 38.2 Severe miles.",
            "Worst conditions on the way: Moderate.",
        )

    def test_average_risk_wording(self) -> None:
        rec = recommend(
            {"A": metrics(moderate=10, hours=3), "B": metrics(moderate=40, hours=1 + 5 / 60)}
        )
        assert rec.explanation[0] == (
            "Lower average risk: 0.10 vs 0.40 on Route B (same No Travel, Severe and High miles)."
        )
        assert rec.explanation[1] == (
            "1 h 55 min slower than the fastest route (Route B), "
            "but has lower average risk (0.10 vs 0.40)."
        )

    def test_high_miles_wording(self) -> None:
        rec = recommend({"A": metrics(high=5), "B": metrics(high=7.25)})
        assert rec.explanation[0] == (
            "Fewest High miles: 5 vs 7.2 on Route B (same No Travel and Severe miles)."
        )

    def test_same_risk_faster(self) -> None:
        rec = recommend({"A": metrics(hours=2), "B": metrics(hours=2.5)})
        assert rec.explanation[0] == "Same risk as Route B, and 30 min faster."

    def test_single_clean_route(self) -> None:
        rec = recommend({"A": metrics(high=10)})
        assert rec.route_id == "A"
        assert rec.decided_by is None
        assert rec.explanation == (
            "Only route found for this trip.",
            "Worst conditions on the way: High.",
        )
