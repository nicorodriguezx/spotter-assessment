"""Fetch up to three driving routes.

OpenRouteService driving-hgv is the primary source. Its hosted API only
computes alternative routes for trips of about 100 km, and at most three of
them. Longer trips keep the single HGV route and fill the rest from the
public OSRM demo (car profile). Results are cached so a repeated plan does
not spend the directions quota again.
"""

import hashlib
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

from routing.services.sampling import Step

TIMEOUT_SECONDS = 30
CACHE_SECONDS = 60 * 60 * 12
METERS_PER_MILE = 1609.344
USER_AGENT = "spotter-assessment/1.0 (weather-aware truck routing assessment)"


class RoutingError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class RouteOption:
    provider: str
    distance_mi: float
    duration_min: float
    points: tuple[tuple[float, float], ...]
    steps: tuple[Step, ...]

    @property
    def geometry(self) -> list[list[float]]:
        """GeoJSON coordinate order: [longitude, latitude]."""
        return [[lon, lat] for lat, lon in self.points]


@dataclass(frozen=True)
class RouteSet:
    routes: tuple[RouteOption, ...]
    note: str


def fetch_routes(
    origin_lat: float,
    origin_lon: float,
    destination_lat: float,
    destination_lon: float,
) -> RouteSet:
    if not settings.ORS_API_KEY:
        raise RoutingError("ORS_API_KEY is not configured on the server.", status=500)

    cache_key = _cache_key(origin_lat, origin_lon, destination_lat, destination_lon)
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    ors_routes, ors_limited, key_rejected = _openrouteservice_routes(
        origin_lat, origin_lon, destination_lat, destination_lon
    )
    osrm_routes: list[RouteOption] = []
    osrm_problem = ""
    if len(ors_routes) < 3:
        osrm_routes, osrm_problem = _osrm_routes(
            origin_lat, origin_lon, destination_lat, destination_lon
        )

    merged = _merge(ors_routes, osrm_routes)
    if not merged:
        if osrm_problem:
            raise RoutingError(osrm_problem, status=404)
        raise RoutingError(
            "No route found between those points. Check that both places are in the United States.",
            status=404,
        )

    note = _note(
        merged,
        ors_limited=ors_limited,
        used_osrm=bool(osrm_routes),
        osrm_problem=osrm_problem,
        key_rejected=key_rejected,
    )
    result = RouteSet(routes=tuple(merged[:3]), note=note)
    cache.set(cache_key, result, CACHE_SECONDS)
    return result


def _openrouteservice_routes(
    origin_lat: float,
    origin_lon: float,
    destination_lat: float,
    destination_lon: float,
) -> tuple[list[RouteOption], bool, bool]:
    """Return HGV routes, whether alternatives were limited, and whether the key was rejected."""
    alternative = _post_ors(origin_lat, origin_lon, destination_lat, destination_lon, alternatives=True)
    if alternative.status_code == 429:
        raise RoutingError(
            "OpenRouteService rate limit reached (40 directions per minute or 2,000 per day). Try again shortly.",
            status=429,
        )
    if alternative.status_code in {401, 403}:
        return [], True, True
    if alternative.status_code == 200:
        routes = _parse_ors(alternative)
        if len(routes) >= 3:
            return routes, False, False
        if routes:
            # Fewer than three alternatives. Keep these and let the caller fill from OSRM.
            return routes, True, False

    # A 400 here is usually the hosted 100 km alternative cap. Ask once more for the
    # single HGV route, which still allows trips up to 6,000 km.
    single = _post_ors(origin_lat, origin_lon, destination_lat, destination_lon, alternatives=False)
    if single.status_code == 429:
        raise RoutingError(
            "OpenRouteService rate limit reached (40 directions per minute or 2,000 per day). Try again shortly.",
            status=429,
        )
    if single.status_code in {401, 403}:
        return [], True, True
    if single.status_code != 200:
        if single.status_code in {400, 404}:
            return [], True, False
        raise RoutingError(_ors_failure_message(single), status=502)
    return _parse_ors(single), True, False


def _post_ors(
    origin_lat: float,
    origin_lon: float,
    destination_lat: float,
    destination_lon: float,
    *,
    alternatives: bool,
) -> requests.Response:
    body: dict = {
        "coordinates": [
            [origin_lon, origin_lat],
            [destination_lon, destination_lat],
        ],
        "instructions": True,
    }
    if alternatives:
        body["alternative_routes"] = {
            "target_count": 3,
            "share_factor": 0.6,
            "weight_factor": 1.4,
        }
    try:
        return requests.post(
            f"{settings.ORS_BASE_URL}/v2/directions/driving-hgv/geojson",
            json=body,
            headers={
                "Authorization": settings.ORS_API_KEY,
                "Content-Type": "application/json",
                "Accept": "application/json, application/geo+json",
                "User-Agent": USER_AGENT,
            },
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException as exc:
        raise RoutingError(
            "OpenRouteService could not be reached. Try again in a moment.",
            status=502,
        ) from exc


def _parse_ors(response: requests.Response) -> list[RouteOption]:
    try:
        payload = response.json()
    except ValueError as exc:
        raise RoutingError("OpenRouteService returned an unreadable response.", status=502) from exc
    features = payload.get("features")
    if features is None and payload.get("type") == "Feature":
        features = [payload]
    routes: list[RouteOption] = []
    for feature in features or []:
        route = _route_from_geometry(
            provider="ors",
            geometry=feature.get("geometry") or {},
            distance_m=_ors_distance_meters(feature),
            duration_s=_ors_duration_seconds(feature),
            steps=_ors_steps(feature),
        )
        if route is not None:
            routes.append(route)
    return routes


def _ors_distance_meters(feature: dict) -> float:
    summary = (feature.get("properties") or {}).get("summary") or {}
    return float(summary.get("distance") or 0)


def _ors_duration_seconds(feature: dict) -> float:
    summary = (feature.get("properties") or {}).get("summary") or {}
    return float(summary.get("duration") or 0)


def _ors_steps(feature: dict) -> list[Step]:
    steps: list[Step] = []
    for segment in (feature.get("properties") or {}).get("segments") or []:
        for step in segment.get("steps") or []:
            distance = float(step.get("distance") or 0) / METERS_PER_MILE
            duration = float(step.get("duration") or 0) / 60
            if distance > 0:
                steps.append(Step(distance_mi=distance, duration_min=duration))
    return steps


def _osrm_routes(
    origin_lat: float,
    origin_lon: float,
    destination_lat: float,
    destination_lon: float,
) -> tuple[list[RouteOption], str]:
    coordinates = f"{origin_lon},{origin_lat};{destination_lon},{destination_lat}"
    try:
        response = requests.get(
            f"{settings.OSRM_BASE_URL}/route/v1/driving/{coordinates}",
            params={
                "alternatives": 2,
                "overview": "full",
                "geometries": "geojson",
                "steps": "true",
            },
            headers={"User-Agent": USER_AGENT},
            timeout=TIMEOUT_SECONDS,
        )
    except requests.RequestException:
        return [], "The OSRM fallback could not be reached."

    if response.status_code == 429:
        return [], "The OSRM fallback is rate limited."
    if response.status_code >= 400:
        return [], "The OSRM fallback could not find a route."
    try:
        payload = response.json()
    except ValueError:
        return [], "The OSRM fallback returned an unreadable response."
    if payload.get("code") == "NoRoute":
        return [], "No driving route was found between those points."

    routes: list[RouteOption] = []
    for item in payload.get("routes") or []:
        steps: list[Step] = []
        for leg in item.get("legs") or []:
            for step in leg.get("steps") or []:
                distance = float(step.get("distance") or 0) / METERS_PER_MILE
                duration = float(step.get("duration") or 0) / 60
                if distance > 0:
                    steps.append(Step(distance_mi=distance, duration_min=duration))
        route = _route_from_geometry(
            provider="osrm",
            geometry=item.get("geometry") or {},
            distance_m=float(item.get("distance") or 0),
            duration_s=float(item.get("duration") or 0),
            steps=steps,
        )
        if route is not None:
            routes.append(route)
    return routes, ""


def _route_from_geometry(
    *,
    provider: str,
    geometry: dict,
    distance_m: float,
    duration_s: float,
    steps: list[Step],
) -> RouteOption | None:
    coordinates = geometry.get("coordinates") or []
    points = tuple(
        (float(pair[1]), float(pair[0]))
        for pair in coordinates
        if isinstance(pair, (list, tuple)) and len(pair) >= 2
    )
    if len(points) < 2 or distance_m <= 0 or duration_s <= 0:
        return None
    return RouteOption(
        provider=provider,
        distance_mi=distance_m / METERS_PER_MILE,
        duration_min=duration_s / 60,
        points=points,
        steps=tuple(steps),
    )


def _merge(primary: list[RouteOption], extra: list[RouteOption]) -> list[RouteOption]:
    merged: list[RouteOption] = []
    seen: set[tuple] = set()
    for route in [*primary, *extra]:
        signature = _signature(route)
        if signature in seen:
            continue
        seen.add(signature)
        merged.append(route)
    return merged


def _signature(route: RouteOption) -> tuple:
    points = route.points
    if len(points) > 40:
        stride = max(1, len(points) // 40)
        points = points[::stride]
    return tuple((round(lat, 3), round(lon, 3)) for lat, lon in points)


def _note(
    routes: list[RouteOption],
    *,
    ors_limited: bool,
    used_osrm: bool,
    osrm_problem: str,
    key_rejected: bool = False,
) -> str:
    parts: list[str] = []
    if key_rejected:
        parts.append(
            "OpenRouteService rejected the API key, so these routes are from the public OSRM demo "
            "(car profile, not HGV). In the HeiGIT account dashboard, use the Copy button for the full "
            "token. It is much longer than the shortened value shown on screen."
        )
    elif used_osrm or ors_limited:
        parts.append(
            "OpenRouteService returned fewer than 3 driving-hgv alternatives. "
            "Hosted alternatives are limited to about 100 km (62 miles) and 3 routes. "
            "Extra options come from the public OSRM demo, which uses a car profile rather than an HGV profile."
        )
    else:
        parts.append("All routes are from OpenRouteService driving-hgv.")
    if osrm_problem and any(route.provider == "ors" for route in routes):
        parts.append(osrm_problem)
    if len(routes) < 3:
        count = len(routes)
        noun = "route" if count == 1 else "routes"
        parts.append(f"Only {count} distinct {noun} were found between these points.")
    return " ".join(parts)


def _ors_failure_message(response: requests.Response) -> str:
    message = ""
    try:
        payload = response.json()
    except ValueError:
        payload = None
    if isinstance(payload, dict):
        error = payload.get("error")
        if isinstance(error, dict):
            message = str(error.get("message") or "")
        elif error:
            message = str(error)
    if response.status_code == 404 or "not found" in message.lower():
        return "No truck route found between those points."
    if message:
        compact = " ".join(message.split())
        return f"OpenRouteService could not route this trip. {compact[:240]}"
    return "OpenRouteService could not route this trip."


def _cache_key(origin_lat: float, origin_lon: float, destination_lat: float, destination_lon: float) -> str:
    coords = tuple(round(value, 4) for value in (origin_lat, origin_lon, destination_lat, destination_lon))
    digest = hashlib.sha256(f"{settings.ORS_BASE_URL}|{coords}".encode()).hexdigest()
    return f"routes-v1-{digest}"
