"""Rank routes by the assessment's strict order.

Miles at each risk level use the half-interval rule: every segment between
checkpoints is split in half. The checkpoint at the start of the segment owns
the first half, and the checkpoint at the end owns the second half. The origin
has no half before it, and the destination has no half after it.

A route with any No Travel miles loses to a route with none. After that the
order is fewest Severe miles, fewest High miles, lowest distance-weighted
average risk, then shortest travel time. Average risk scores Low 0, Moderate 1,
High 2, Severe 3, and No Travel 4.
"""

from dataclasses import dataclass

RISK_LEVELS = ("low", "moderate", "high", "severe", "no_travel")
RISK_SCORES = {"low": 0, "moderate": 1, "high": 2, "severe": 3, "no_travel": 4}
_MILE_EPSILON = 1e-6


@dataclass(frozen=True)
class ScoredRoute:
    id: str
    miles_by_risk: dict[str, float]
    avg_risk: float
    duration_min: float


def miles_by_risk(checkpoints: list[tuple[float, str]]) -> dict[str, float]:
    """checkpoints are (mile, risk label) in any order."""
    totals = {level: 0.0 for level in RISK_LEVELS}
    ordered = sorted(checkpoints, key=lambda item: item[0])
    for (start_mile, start_risk), (end_mile, end_risk) in zip(ordered, ordered[1:]):
        length = end_mile - start_mile
        if length <= 0:
            continue
        half = length / 2
        totals[start_risk] += half
        totals[end_risk] += half
    return totals


def average_risk(miles: dict[str, float]) -> float:
    total = sum(miles.get(level, 0.0) for level in RISK_LEVELS)
    if total <= _MILE_EPSILON:
        return 0.0
    weighted = sum(RISK_SCORES[level] * miles.get(level, 0.0) for level in RISK_LEVELS)
    return weighted / total


def recommend(routes: list[ScoredRoute]) -> tuple[str, str]:
    if not routes:
        raise ValueError("At least one route is required")
    ordered = sorted(routes, key=_sort_key)
    winner = ordered[0]
    runner_up = ordered[1] if len(ordered) > 1 else None
    return winner.id, _reason(winner, runner_up)


def _sort_key(route: ScoredRoute) -> tuple:
    miles = route.miles_by_risk
    blocked = 0 if miles.get("no_travel", 0.0) <= _MILE_EPSILON else 1
    return (
        blocked,
        miles.get("severe", 0.0),
        miles.get("high", 0.0),
        route.avg_risk,
        route.duration_min,
    )


def _reason(winner: ScoredRoute, runner_up: ScoredRoute | None) -> str:
    if runner_up is None:
        return "Only one route was found."
    if _sort_key(winner) == _sort_key(runner_up):
        return "The routes tie on weather risk and travel time, so the first one is shown as recommended."

    winner_miles = winner.miles_by_risk
    other_miles = runner_up.miles_by_risk
    if other_miles.get("no_travel", 0.0) > _MILE_EPSILON and winner_miles.get("no_travel", 0.0) <= _MILE_EPSILON:
        return (
            "Recommended because it has no No Travel miles. "
            "A route with any No Travel miles is ranked below every route that can be driven."
        )
    if winner_miles.get("severe", 0.0) < other_miles.get("severe", 0.0) - _MILE_EPSILON:
        return (
            "Recommended because it has the fewest Severe miles "
            f"({_miles(winner_miles.get('severe', 0.0))} vs {_miles(other_miles.get('severe', 0.0))})."
        )
    if winner_miles.get("high", 0.0) < other_miles.get("high", 0.0) - _MILE_EPSILON:
        return (
            "Recommended because it has the fewest High miles "
            f"({_miles(winner_miles.get('high', 0.0))} vs {_miles(other_miles.get('high', 0.0))})."
        )
    if winner.avg_risk < runner_up.avg_risk - 1e-9:
        return (
            "Recommended because it has the lowest average risk "
            f"({winner.avg_risk:.2f} vs {runner_up.avg_risk:.2f})."
        )
    return (
        "Recommended because it has the shortest travel time "
        f"({_minutes(winner.duration_min)} vs {_minutes(runner_up.duration_min)})."
    )


def _miles(value: float) -> str:
    return f"{value:.1f} mi"


def _minutes(value: float) -> str:
    total = int(round(value))
    hours, minutes = divmod(total, 60)
    if hours:
        return f"{hours} h {minutes} min"
    return f"{minutes} min"
