"""Resolve US place names with the Open-Meteo geocoding API.

Autocomplete uses this instead of OpenRouteService so typing does not spend
the directions quota. Queries shorter than two characters match nothing.
"""

import hashlib
from dataclasses import dataclass

import requests
from django.conf import settings
from django.core.cache import cache

TIMEOUT_SECONDS = 20
CACHE_SECONDS = 60 * 60 * 6


class GeocodeError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class Place:
    label: str
    lat: float
    lon: float


def search_places(query: str) -> list[Place]:
    cleaned = " ".join(query.split())
    if len(cleaned) < 2:
        return []
    digest = hashlib.sha256(cleaned.casefold().encode()).hexdigest()
    cache_key = f"geocode-v1-{digest}"
    cached = cache.get(cache_key)
    if cached is not None:
        return cached

    try:
        response = requests.get(
            settings.OPEN_METEO_GEOCODE_URL,
            params={
                "name": cleaned,
                "count": 5,
                "language": "en",
                "format": "json",
                "countryCode": "US",
            },
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": "spotter-assessment/1.0"},
        )
    except requests.RequestException as exc:
        raise GeocodeError(
            "Geocoding could not be reached. Try again in a moment.",
            status=502,
        ) from exc

    if response.status_code == 429:
        raise GeocodeError(
            "Geocoding is rate limited. Wait a moment and try again.",
            status=429,
        )
    if response.status_code >= 400:
        raise GeocodeError(
            "Geocoding failed. Check the place name and try again.",
            status=502,
        )
    try:
        payload = response.json()
    except ValueError as exc:
        raise GeocodeError("Geocoding returned an unreadable response.", status=502) from exc

    places = [_place(item) for item in payload.get("results") or [] if _has_coordinates(item)]
    cache.set(cache_key, places, CACHE_SECONDS)
    return places


def geocode_one(query: str) -> Place:
    places = search_places(query)
    if not places:
        raise GeocodeError(
            f'No US location found for "{query.strip()}". '
            'Try a city and state, such as "Dallas, Texas".'
        )
    return places[0]


def _has_coordinates(item: dict) -> bool:
    return item.get("latitude") is not None and item.get("longitude") is not None


def _place(item: dict) -> Place:
    name = str(item.get("name") or "Unknown place")
    admin = item.get("admin1")
    label = f"{name}, {admin}" if admin else name
    return Place(label=label, lat=float(item["latitude"]), lon=float(item["longitude"]))
