"""Route metrics, ranking and the "why this route" explanation.

Each checkpoint stands for the miles it covers (see ``checkpoints.py``), so a
route's miles per risk level add up to its length. Routes are ranked by, in
order:

1. fewest No Travel miles;
2. fewest Severe miles;
3. fewest High miles;
4. lowest average risk (level score 0-4 weighted by miles);
5. shortest total time (driving plus HOS stops).

Miles are compared at 0.1 mi and the average at 0.01, so float noise never
decides. A route with any No Travel miles is never recommended: if every route
has some, the least bad one is reported but ``route_id`` is ``None``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass

from trips.domain.risk import RiskLevel


@dataclass(frozen=True)
class CheckpointRisk:
    """What the metrics need from one assessed checkpoint."""

    mile: float
    covered_mi: float
    level: RiskLevel


@dataclass(frozen=True)
class RouteMetrics:
    length_mi: float
    total_time_s: float
    miles_by_level: dict[RiskLevel, float]
    avg_risk: float
    max_level: RiskLevel
    first_no_travel_mile: float | None

    @property
    def no_travel_mi(self) -> float:
        return self.miles_by_level[RiskLevel.NO_TRAVEL]

    @property
    def severe_mi(self) -> float:
        return self.miles_by_level[RiskLevel.SEVERE]

    @property
    def high_mi(self) -> float:
        return self.miles_by_level[RiskLevel.HIGH]


def route_metrics(
    checkpoints: Sequence[CheckpointRisk], *, length_mi: float, total_time_s: float
) -> RouteMetrics:
    if not checkpoints:
        raise ValueError("a route needs at least one checkpoint")
    if length_mi <= 0:
        raise ValueError("route length must be positive")
    miles = dict.fromkeys(RiskLevel, 0.0)
    for cp in checkpoints:
        miles[cp.level] += cp.covered_mi
    weighted = sum(int(level) * mi for level, mi in miles.items())
    first_block = next((cp.mile for cp in checkpoints if cp.level is RiskLevel.NO_TRAVEL), None)
    return RouteMetrics(
        length_mi=length_mi,
        total_time_s=total_time_s,
        miles_by_level={level: round(mi, 1) for level, mi in miles.items()},
        avg_risk=round(weighted / length_mi, 2),
        max_level=max(cp.level for cp in checkpoints),
        first_no_travel_mile=first_block,
    )


@dataclass(frozen=True)
class Criterion:
    code: str
    label: str
    value: Callable[[RouteMetrics], float]
    unit: str


CRITERIA = (
    Criterion("no_travel_miles", "No Travel miles", lambda m: m.no_travel_mi, "mi"),
    Criterion("severe_miles", "Severe miles", lambda m: m.severe_mi, "mi"),
    Criterion("high_miles", "High miles", lambda m: m.high_mi, "mi"),
    Criterion("avg_risk", "average risk", lambda m: m.avg_risk, ""),
    Criterion("total_time", "total time", lambda m: m.total_time_s, "s"),
)


def rank_key(metrics: RouteMetrics) -> tuple[float, ...]:
    return tuple(c.value(metrics) for c in CRITERIA)


@dataclass(frozen=True)
class Recommendation:
    route_id: str | None
    """The recommended route, or ``None`` when every route has No Travel miles."""
    best_available_id: str
    ranking: tuple[str, ...]
    all_no_travel: bool
    decided_by: str | None
    """Code of the criterion that separated the winner from the runner-up."""
    explanation: tuple[str, ...]


def recommend(routes: dict[str, RouteMetrics]) -> Recommendation:
    """Rank routes (given in provider order, which breaks full ties)."""
    if not routes:
        raise ValueError("need at least one route")
    order = sorted(routes, key=lambda rid: rank_key(routes[rid]))
    best_id = order[0]
    best = routes[best_id]
    all_no_travel = best.no_travel_mi > 0

    decided_by = None
    if len(order) > 1:
        runner_up = routes[order[1]]
        decided_by = next((c.code for c in CRITERIA if c.value(best) != c.value(runner_up)), "tie")

    if all_no_travel:
        explanation = _no_travel_explanation(best_id, best, len(routes))
    else:
        explanation = _explanation(best_id, order, routes)
    return Recommendation(
        route_id=None if all_no_travel else best_id,
        best_available_id=best_id,
        ranking=tuple(order),
        all_no_travel=all_no_travel,
        decided_by=decided_by,
        explanation=tuple(explanation),
    )


def _explanation(best_id: str, order: list[str], routes: dict[str, RouteMetrics]) -> list[str]:
    best = routes[best_id]
    lines: list[str] = []
    if len(order) == 1:
        lines.append("Only route found for this trip.")
    else:
        lines.append(_versus(best_id, best, order[1], routes[order[1]]))
        fastest_id = min(routes, key=lambda rid: routes[rid].total_time_s)
        fastest = routes[fastest_id]
        if fastest_id == best_id or fastest.total_time_s == best.total_time_s:
            lines.append("It is also the fastest route.")
        else:
            lines.append(_trade_off(best, fastest_id, fastest))
    lines.append(f"Worst conditions on the way: {best.max_level.label}.")
    return lines


def _versus(best_id: str, best: RouteMetrics, other_id: str, other: RouteMetrics) -> str:
    for i, c in enumerate(CRITERIA):
        mine, theirs = c.value(best), c.value(other)
        if mine == theirs:
            continue
        if c.code == "total_time":
            return f"Same risk as Route {other_id}, and {_duration(theirs - mine)} faster."
        word = "Lower" if c.code == "avg_risk" else "Fewest"
        text = f"{word} {c.label}: {_number(mine, c)} vs {_number(theirs, c)} on Route {other_id}"
        tied_miles = [x.label.removesuffix(" miles") for x in CRITERIA[:i]]
        if tied_miles:
            text += f" (same {_join(tied_miles)} miles)"
        return text + "."
    return f"Ties with Route {other_id} on every criterion; listed first by the router."


def _trade_off(best: RouteMetrics, fastest_id: str, fastest: RouteMetrics) -> str:
    """Why a slower route wins: the first criterion where it beats the fastest."""
    slower = _duration(best.total_time_s - fastest.total_time_s)
    lead = f"{slower} slower than the fastest route (Route {fastest_id})"
    for c in CRITERIA[:-1]:
        mine, theirs = c.value(best), c.value(fastest)
        if mine < theirs:
            if c.code == "avg_risk":
                gain = f"has lower average risk ({_number(mine, c)} vs {_number(theirs, c)})"
            else:
                gain = f"avoids {_number(theirs - mine)} {c.label}"
            return f"{lead}, but {gain}."
    return f"{lead}."


def _no_travel_explanation(best_id: str, best: RouteMetrics, count: int) -> list[str]:
    where = (
        f" The first one is at mile {best.first_no_travel_mile:,.0f}."
        if best.first_no_travel_mile is not None
        else ""
    )
    every = "Every route crosses" if count > 1 else "The only route crosses"
    return [
        f"{every} No Travel conditions, so no route is recommended.",
        f"Least bad: Route {best_id}, with {_number(best.no_travel_mi)} mi of No Travel.{where}",
        "Consider a later departure or waiting for conditions to improve.",
    ]


def _number(value: float, criterion: Criterion | None = None) -> str:
    if criterion is not None and criterion.code == "avg_risk":
        return f"{value:.2f}"
    return f"{round(value, 1):,g}"


def _duration(seconds: float) -> str:
    minutes = round(seconds / 60)
    hours, minutes = divmod(minutes, 60)
    return f"{hours} h {minutes:02d} min" if hours else f"{minutes} min"


def _join(items: list[str]) -> str:
    if len(items) <= 2:
        return " and ".join(items)
    return ", ".join(items[:-1]) + " and " + items[-1]
