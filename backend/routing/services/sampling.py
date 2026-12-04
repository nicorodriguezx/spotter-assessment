"""Walk a route polyline and place checkpoints on a mile interval.

Positions follow the line. Driving time follows the router's step durations
when those are present, scaled so the destination ETA matches the route's
total duration. Without steps, time is spread in proportion to distance.
The last checkpoint is always the destination.
"""

import math
from dataclasses import dataclass
from datetime import datetime, timedelta

EARTH_RADIUS_MI = 3958.7613
_MILE_EPSILON = 1e-6


@dataclass(frozen=True)
class Step:
    distance_mi: float
    duration_min: float


@dataclass(frozen=True)
class CheckpointSample:
    lat: float
    lon: float
    mile: float
    duration_min: float
    eta: datetime


def haversine_mi(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lon = math.radians(lon2 - lon1)
    a = math.sin(d_phi / 2) ** 2 + math.cos(phi1) * math.cos(phi2) * math.sin(d_lon / 2) ** 2
    return 2 * EARTH_RADIUS_MI * math.asin(math.sqrt(min(1.0, a)))


def polyline_length_mi(points: list[tuple[float, float]]) -> float:
    return _cumulative_miles(points)[-1] if points else 0.0


def sample_checkpoints(
    points: list[tuple[float, float]],
    *,
    total_duration_min: float,
    interval_miles: float,
    departure: datetime,
    steps: list[Step] | None = None,
) -> list[CheckpointSample]:
    """points are (lat, lon) in travel order."""
    if interval_miles <= 0:
        raise ValueError("interval_miles must be positive")
    if not points:
        raise ValueError("A route needs at least one point")
    if len(points) == 1 or polyline_length_mi(points) <= _MILE_EPSILON:
        lat, lon = points[-1]
        return [
            CheckpointSample(
                lat=lat,
                lon=lon,
                mile=0.0,
                duration_min=0.0,
                eta=departure,
            )
        ]

    cumulative = _cumulative_miles(points)
    total_miles = cumulative[-1]
    targets = _mile_targets(total_miles, interval_miles)
    samples: list[CheckpointSample] = []
    for mile in targets:
        lat, lon = _point_at_mile(points, cumulative, mile)
        elapsed = _duration_at_mile(mile, total_miles, total_duration_min, steps)
        samples.append(
            CheckpointSample(
                lat=lat,
                lon=lon,
                mile=mile,
                duration_min=elapsed,
                eta=departure + timedelta(minutes=elapsed),
            )
        )
    return samples


def _mile_targets(total_miles: float, interval_miles: float) -> list[float]:
    targets = [0.0]
    mile = interval_miles
    while mile < total_miles - _MILE_EPSILON:
        targets.append(mile)
        mile += interval_miles
    if total_miles > _MILE_EPSILON:
        targets.append(total_miles)
    return targets


def _cumulative_miles(points: list[tuple[float, float]]) -> list[float]:
    cumulative = [0.0]
    for start, end in zip(points, points[1:]):
        cumulative.append(cumulative[-1] + haversine_mi(start[0], start[1], end[0], end[1]))
    return cumulative


def _point_at_mile(
    points: list[tuple[float, float]],
    cumulative: list[float],
    mile: float,
) -> tuple[float, float]:
    if mile <= 0:
        return points[0]
    if mile >= cumulative[-1]:
        return points[-1]
    for index in range(1, len(cumulative)):
        if cumulative[index] >= mile - _MILE_EPSILON:
            span = cumulative[index] - cumulative[index - 1]
            fraction = 0.0 if span <= _MILE_EPSILON else (mile - cumulative[index - 1]) / span
            lat1, lon1 = points[index - 1]
            lat2, lon2 = points[index]
            return (
                lat1 + (lat2 - lat1) * fraction,
                lon1 + (lon2 - lon1) * fraction,
            )
    return points[-1]


def _duration_at_mile(
    mile: float,
    total_miles: float,
    total_duration_min: float,
    steps: list[Step] | None,
) -> float:
    if total_miles <= _MILE_EPSILON or mile <= 0:
        return 0.0
    if mile >= total_miles - _MILE_EPSILON:
        return total_duration_min
    usable = [step for step in (steps or []) if step.distance_mi > 0]
    step_miles = sum(step.distance_mi for step in usable)
    if not usable or step_miles <= 0:
        return total_duration_min * (mile / total_miles)

    step_minutes = sum(step.duration_min for step in usable)
    scale = (total_duration_min / step_minutes) if step_minutes > 0 else 0.0
    target = (mile / total_miles) * step_miles
    travelled = 0.0
    elapsed = 0.0
    for step in usable:
        next_mile = travelled + step.distance_mi
        if next_mile >= target - _MILE_EPSILON:
            portion = (target - travelled) / step.distance_mi
            return elapsed + step.duration_min * portion * scale
        travelled = next_mile
        elapsed += step.duration_min * scale
    return total_duration_min
