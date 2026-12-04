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


def sample_corridor(
    routes: list[list[tuple[float, float]]],
    *,
    spacing_mi: float = 20,
    offset_mi: float = 8,
    cap: int = 250,
) -> list[tuple[float, float]]:
    """Coarse points along each route, plus a buffer on either side.

    Coordinates are rounded to two decimals so they share forecast cells.
    The list is capped so one plan stays a handful of weather requests.
    """
    found: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for points in routes:
        if len(points) < 2:
            continue
        cumulative = _cumulative_miles(points)
        total = cumulative[-1]
        mile = 0.0
        while True:
            position = min(mile, total)
            lat, lon = _point_at_mile(points, cumulative, position)
            bearing = _bearing_at(points, cumulative, position)
            for candidate in (
                (lat, lon),
                _offset_miles(lat, lon, bearing + 90, offset_mi),
                _offset_miles(lat, lon, bearing - 90, offset_mi),
            ):
                cell = (round(candidate[0], 2), round(candidate[1], 2))
                if cell not in seen:
                    seen.add(cell)
                    found.append(cell)
            if mile >= total - _MILE_EPSILON:
                break
            mile += spacing_mi
    if len(found) <= cap:
        return found
    stride = len(found) / cap
    return [found[min(len(found) - 1, int(index * stride))] for index in range(cap)]


def _bearing_at(
    points: list[tuple[float, float]],
    cumulative: list[float],
    mile: float,
) -> float:
    for index in range(1, len(cumulative)):
        if cumulative[index] >= mile - _MILE_EPSILON:
            lat1, lon1 = points[index - 1]
            lat2, lon2 = points[index]
            return _bearing(lat1, lon1, lat2, lon2)
    lat1, lon1 = points[-2]
    lat2, lon2 = points[-1]
    return _bearing(lat1, lon1, lat2, lon2)


def _bearing(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_lon = math.radians(lon2 - lon1)
    y = math.sin(d_lon) * math.cos(phi2)
    x = math.cos(phi1) * math.sin(phi2) - math.sin(phi1) * math.cos(phi2) * math.cos(d_lon)
    return (math.degrees(math.atan2(y, x)) + 360) % 360


def _offset_miles(lat: float, lon: float, bearing_deg: float, distance_mi: float) -> tuple[float, float]:
    angular = distance_mi / EARTH_RADIUS_MI
    bearing = math.radians(bearing_deg)
    lat1 = math.radians(lat)
    lon1 = math.radians(lon)
    lat2 = math.asin(
        math.sin(lat1) * math.cos(angular) + math.cos(lat1) * math.sin(angular) * math.cos(bearing)
    )
    lon2 = lon1 + math.atan2(
        math.sin(bearing) * math.sin(angular) * math.cos(lat1),
        math.cos(angular) - math.sin(lat1) * math.sin(lat2),
    )
    return math.degrees(lat2), (math.degrees(lon2) + 540) % 360 - 180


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
