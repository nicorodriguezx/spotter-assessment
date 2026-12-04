import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services.weather import conditions_at, forecasts_for, parse_forecast_payload

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "open_meteo_hourly.json"
SETTINGS = {
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    "OPEN_METEO_FORECAST_URL": "https://api.open-meteo.com/v1/forecast",
}


def _body(lat: float, lon: float, wind: float) -> dict:
    return {
        "latitude": lat,
        "longitude": lon,
        "hourly": {
            "time": ["2026-12-05T12:00", "2026-12-05T13:00"],
            "wind_speed_10m": [wind, wind],
            "rain": [0.0, 0.0],
            "snowfall": [0.0, 0.0],
        },
    }


class FakeResponse:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload

    def json(self):
        return self._payload


@override_settings(**SETTINGS)
class WeatherTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_recorded_sample_picks_the_hour_nearest_the_eta(self):
        payload = json.loads(FIXTURE.read_text(encoding="utf-8"))
        series = parse_forecast_payload(payload)
        before = conditions_at(series, datetime(2026, 12, 5, 13, 20, tzinfo=timezone.utc))
        after = conditions_at(series, datetime(2026, 12, 5, 14, 40, tzinfo=timezone.utc))
        self.assertEqual(before.observed_at, datetime(2026, 12, 5, 13, tzinfo=timezone.utc))
        self.assertEqual(before.wind_mph, 10.2)
        self.assertEqual(before.rain_in_hr, 0.0)
        self.assertEqual(after.observed_at, datetime(2026, 12, 5, 15, tzinfo=timezone.utc))
        self.assertEqual(after.wind_mph, 12.5)
        self.assertEqual(after.snow_in_hr, 1.25)
        # The recorded 15:00 rain value is null and must not become a risk by itself.
        self.assertEqual(after.rain_in_hr, 0.0)

    def test_exact_midpoint_uses_the_earlier_hour(self):
        series = parse_forecast_payload(_body(32.0, -96.0, 5))
        observed = conditions_at(series, datetime(2026, 12, 5, 12, 30, tzinfo=timezone.utc))
        self.assertEqual(observed.observed_at, datetime(2026, 12, 5, 12, tzinfo=timezone.utc))

    @patch("routing.services.weather.requests.get")
    def test_batches_locations_and_requests_truck_units(self, get):
        def respond(*_args, **kwargs):
            params = kwargs["params"]
            lats = [float(value) for value in params["latitude"].split(",")]
            lons = [float(value) for value in params["longitude"].split(",")]
            return FakeResponse([_body(lat, lon, 8) for lat, lon in zip(lats, lons)])

        get.side_effect = respond
        points = [(30 + index / 10, -97) for index in range(60)]
        series = forecasts_for(points)
        self.assertEqual(len(series), 60)
        self.assertEqual(get.call_count, 2)
        first_params = get.call_args_list[0].kwargs["params"]
        self.assertEqual(len(first_params["latitude"].split(",")), 50)
        self.assertEqual(first_params["wind_speed_unit"], "mph")
        self.assertEqual(first_params["precipitation_unit"], "inch")
        self.assertEqual(first_params["hourly"], "wind_speed_10m,rain,snowfall")
        self.assertEqual(first_params["timezone"], "UTC")

    @patch("routing.services.weather.requests.get")
    def test_nearby_points_share_one_cached_cell(self, get):
        get.return_value = FakeResponse(_body(32.78, -96.8, 36))
        forecasts_for([(32.776, -96.804), (32.781, -96.799)])
        forecasts_for([(32.776, -96.804)])
        self.assertEqual(get.call_count, 1)
        self.assertNotIn(",", get.call_args.kwargs["params"]["latitude"])

    def test_eta_far_outside_the_sample_stays_on_the_nearest_end(self):
        series = parse_forecast_payload(json.loads(FIXTURE.read_text(encoding="utf-8")))
        later = conditions_at(series, series.times[-1] + timedelta(hours=30))
        self.assertEqual(later.observed_at, series.times[-1])
