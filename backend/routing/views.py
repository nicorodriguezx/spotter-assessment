import uuid
from datetime import timedelta

from django.core.cache import cache
from rest_framework.decorators import api_view
from rest_framework.response import Response

from routing.serializers import PlanSerializer
from routing.services.geocoding import GeocodeError, Place, geocode_one, search_places
from routing.services.recommend import ScoredRoute, average_risk, miles_by_risk, recommend
from routing.services.risk import RISK_LABELS, checkpoint_risk
from routing.services.routes import RoutingError, fetch_routes
from routing.services.sampling import sample_checkpoints, sample_corridor
from routing.services.weather import WeatherError, conditions_at, forecasts_for

HEATMAP_HOURS = 49
HEATMAP_CACHE_SECONDS = 60 * 30

PROVIDER_LABELS = {
    "ors": "OpenRouteService HGV",
    "osrm": "OSRM car fallback",
}


@api_view(["GET"])
def geocode(request):
    try:
        places = search_places(request.GET.get("q", ""))
    except GeocodeError as exc:
        return Response({"detail": str(exc)}, status=exc.status)
    return Response(
        {
            "results": [
                {"label": place.label, "lat": place.lat, "lon": place.lon} for place in places
            ]
        }
    )


@api_view(["GET"])
def heatmap(request):
    heatmap_id = request.GET.get("id", "").strip()
    if not heatmap_id:
        return Response({"detail": "Missing heatmap id."}, status=400)
    payload = cache.get(f"heatmap-{heatmap_id}")
    if payload is None:
        return Response(
            {"detail": "That forecast is no longer cached. Plan the trip again."},
            status=404,
        )
    return Response(payload)


@api_view(["POST"])
def plan(request):
    serializer = PlanSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=400)
    data = serializer.validated_data
    try:
        origin = geocode_one(data["origin"])
        destination = geocode_one(data["destination"])
        if _same_place(origin, destination):
            return Response(
                {"detail": "Origin and destination resolve to the same place. Choose two different cities."},
                status=400,
            )
        route_set = fetch_routes(origin.lat, origin.lon, destination.lat, destination.lon)
        payload = _assemble_plan(
            route_set=route_set,
            departure=data["departure"],
            load_lb=data["load_lb"],
            interval_miles=data["interval_miles"],
        )
    except GeocodeError as exc:
        return Response({"detail": str(exc)}, status=exc.status)
    except RoutingError as exc:
        return Response({"detail": str(exc)}, status=exc.status)
    except WeatherError as exc:
        return Response({"detail": str(exc)}, status=exc.status)
    return Response(payload)


def _assemble_plan(*, route_set, departure, load_lb: float, interval_miles: int) -> dict:
    sampled = [
        sample_checkpoints(
            list(route.points),
            total_duration_min=route.duration_min,
            interval_miles=interval_miles,
            departure=departure,
            steps=list(route.steps),
        )
        for route in route_set.routes
    ]
    flat_points = [(sample.lat, sample.lon) for samples in sampled for sample in samples]
    corridor = sample_corridor([list(route.points) for route in route_set.routes])
    forecasts = forecasts_for([*flat_points, *corridor])
    corridor_forecasts = forecasts[len(flat_points) :]

    routes_payload = []
    scored: list[ScoredRoute] = []
    cursor = 0
    for index, (route, samples) in enumerate(zip(route_set.routes, sampled), start=1):
        checkpoints = []
        for sample in samples:
            conditions = conditions_at(forecasts[cursor], sample.eta)
            cursor += 1
            risk = checkpoint_risk(
                conditions.wind_mph,
                conditions.rain_in_hr,
                conditions.snow_in_hr,
                load_lb,
            )
            checkpoints.append(
                {
                    "lat": round(sample.lat, 5),
                    "lon": round(sample.lon, 5),
                    "mile": round(sample.mile, 2),
                    "eta": sample.eta.isoformat(),
                    "wind_mph": round(conditions.wind_mph, 1),
                    "rain_in_hr": round(conditions.rain_in_hr, 3),
                    "snow_in_hr": round(conditions.snow_in_hr, 3),
                    "risk": risk.label,
                }
            )
        raw_miles = miles_by_risk([(item["mile"], item["risk"]) for item in checkpoints])
        avg = average_risk(raw_miles)
        route_id = f"route-{index}"
        routes_payload.append(
            {
                "id": route_id,
                "provider": route.provider,
                "summary": _summary(route),
                "distance_mi": round(route.distance_mi, 1),
                "duration_min": round(route.duration_min, 1),
                "geometry": {"type": "LineString", "coordinates": route.geometry},
                "checkpoints": checkpoints,
                "miles_by_risk": {level: round(raw_miles[level], 2) for level in RISK_LABELS},
                "avg_risk": round(avg, 3),
                "has_no_travel": raw_miles["no_travel"] > 0.01,
            }
        )
        scored.append(
            ScoredRoute(
                id=route_id,
                miles_by_risk=raw_miles,
                avg_risk=avg,
                duration_min=route.duration_min,
            )
        )

    recommended_id, reason = recommend(scored)
    heatmap_payload = _heatmap_payload(
        corridor,
        corridor_forecasts,
        departure=departure,
        load_lb=load_lb,
    )
    return {
        "routes": routes_payload,
        "recommended_route_id": recommended_id,
        "reason": reason,
        "routes_note": route_set.note,
        "interval_miles": interval_miles,
        "load_lb": load_lb,
        "departure": departure.isoformat(),
        "heatmap": heatmap_payload,
    }


def _heatmap_payload(points, forecasts, *, departure, load_lb: float) -> dict:
    payload_points = []
    for (lat, lon), series in zip(points, forecasts):
        scores = []
        for hour in range(HEATMAP_HOURS):
            conditions = conditions_at(series, departure + timedelta(hours=hour))
            level = checkpoint_risk(
                conditions.wind_mph,
                conditions.rain_in_hr,
                conditions.snow_in_hr,
                load_lb,
            )
            scores.append(int(level))
        payload_points.append({"lat": lat, "lon": lon, "scores": scores})
    heatmap_id = uuid.uuid4().hex
    payload = {"id": heatmap_id, "points": payload_points}
    cache.set(f"heatmap-{heatmap_id}", payload, HEATMAP_CACHE_SECONDS)
    return payload


def _summary(route) -> str:
    source = PROVIDER_LABELS.get(route.provider, route.provider)
    return f"{route.distance_mi:.0f} mi · {_format_duration(route.duration_min)} · {source}"


def _format_duration(minutes: float) -> str:
    total = int(round(minutes))
    hours, mins = divmod(total, 60)
    if hours:
        return f"{hours} h {mins} min"
    return f"{mins} min"


def _same_place(origin: Place, destination: Place) -> bool:
    return abs(origin.lat - destination.lat) < 0.02 and abs(origin.lon - destination.lon) < 0.02
