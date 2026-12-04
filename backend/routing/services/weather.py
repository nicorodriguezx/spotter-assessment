"""Hourly forecast lookup for checkpoints and the heatmap.

Open-Meteo hourly rain and snowfall are the preceding-hour sum. With
precipitation_unit=inch they are inches per hour. wind_speed_10m is the
instantaneous speed at that hour, requested in mph. The value used for a
checkpoint is the hour closest to its ETA. Null samples are treated as 0.
"""

import hashlib
from dataclasses import dataclass
from datetime import datetime, timezone

import requests
from django.conf import settings
from django.core.cache import cache

TIMEOUT_SECONDS = 30
CACHE_SECONDS = 60 * 30
CHUNK_SIZE = 50
USER_AGENT = "spotter-assessment/1.0 (weather-aware truck routing assessment)"


class WeatherError(Exception):
    def __init__(self, message: str, status: int = 502):
        super().__init__(message)
        self.status = status


@dataclass(frozen=True)
class HourlySeries:
    times: tuple[datetime, ...]
    wind_mph: tuple[float | None, ...]
    rain_in_hr: tuple[float | None, ...]
    snow_in_hr: tuple[float | None, ...]


@dataclass(frozen=True)
class Conditions:
    wind_mph: float
    rain_in_hr: float
    snow_in_hr: float
    observed_at: datetime


def forecasts_for(points: list[tuple[float, float]]) -> list[HourlySeries]:
    """Return one hourly series per point, in the same order."""
    if not points:
        return []
    cells = [_cell(lat, lon) for lat, lon in points]
    unique: list[tuple[float, float]] = []
    seen: set[tuple[float, float]] = set()
    for cell in cells:
        if cell not in seen:
            seen.add(cell)
            unique.append(cell)

    resolved: dict[tuple[float, float], HourlySeries] = {}
    missing: list[tuple[float, float]] = []
    for cell in unique:
        cached = cache.get(_cache_key(cell))
        if cached is not None:
            resolved[cell] = cached
        else:
            missing.append(cell)

    for chunk in _chunks(missing, CHUNK_SIZE):
        fetched = _fetch_chunk(chunk)
        for cell, series in zip(chunk, fetched):
            cache.set(_cache_key(cell), series, CACHE_SECONDS)
            resolved[cell] = series

    return [resolved[cell] for cell in cells]


def conditions_at(series: HourlySeries, eta: datetime) -> Conditions:
    if not series.times:
        raise WeatherError("The forecast did not include any hours.")
    when = eta if eta.tzinfo is not None else eta.replace(tzinfo=timezone.utc)
    when = when.astimezone(timezone.utc)
    index = min(range(len(series.times)), key=lambda item: (abs(series.times[item] - when), item))
    return Conditions(
        wind_mph=_number(series.wind_mph[index]),
        rain_in_hr=_number(series.rain_in_hr[index]),
        snow_in_hr=_number(series.snow_in_hr[index]),
        observed_at=series.times[index],
    )


def parse_forecast_payload(payload: dict) -> HourlySeries:
    hourly = payload.get("hourly") or {}
    times = tuple(_parse_time(value) for value in hourly.get("time") or [])
    wind = tuple(hourly.get("wind_speed_10m") or [])
    rain = tuple(hourly.get("rain") or [])
    snow = tuple(hourly.get("snowfall") or [])
    count = len(times)
    if count == 0 or len(wind) != count or len(rain) != count or len(snow) != count:
        raise WeatherError("Open-Meteo returned an incomplete hourly forecast.")
    return HourlySeries(times=times, wind_mph=wind, rain_in_hr=rain, snow_in_hr=snow)


def _fetch_chunk(cells: list[tuple[float, float]]) -> list[HourlySeries]:
    params = {
        "latitude": ",".join(str(lat) for lat, _lon in cells),
        "longitude": ",".join(str(lon) for _lat, lon in cells),
        "hourly": "wind_speed_10m,rain,snowfall",
        "wind_speed_unit": "mph",
        "precipitation_unit": "inch",
        "timezone": "UTC",
        "forecast_days": 10,
    }
    try:
        response = requests.get(
            settings.OPEN_METEO_FORECAST_URL,
            params=params,
            timeout=TIMEOUT_SECONDS,
            headers={"User-Agent": USER_AGENT},
        )
    except requests.RequestException as exc:
        raise WeatherError("The weather service could not be reached. Try again in a moment.") from exc
    if response.status_code == 429:
        raise WeatherError("The weather service is rate limited. Try again in a moment.", status=429)
    if response.status_code >= 400:
        raise WeatherError("The weather service rejected the forecast request.", status=502)
    try:
        payload = response.json()
    except ValueError as exc:
        raise WeatherError("The weather service returned an unreadable forecast.") from exc

    bodies = payload if isinstance(payload, list) else [payload]
    if len(bodies) != len(cells):
        raise WeatherError("The weather service returned a different number of locations than requested.")
    return [parse_forecast_payload(body) for body in bodies]


def _cell(lat: float, lon: float) -> tuple[float, float]:
    return (round(lat, 2), round(lon, 2))


def _cache_key(cell: tuple[float, float]) -> str:
    digest = hashlib.sha256(f"{cell[0]:.2f},{cell[1]:.2f}".encode()).hexdigest()
    return f"weather-v1-{digest}"


def _chunks(items: list[tuple[float, float]], size: int):
    for start in range(0, len(items), size):
        yield items[start : start + size]


def _parse_time(value: str) -> datetime:
    parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def _number(value: float | None) -> float:
    if value is None:
        return 0.0
    return float(value)
