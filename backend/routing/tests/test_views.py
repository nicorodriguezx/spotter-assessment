from datetime import datetime
from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings
from rest_framework.test import APIClient

SETTINGS = {
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    "ORS_API_KEY": "test-key",
    "ORS_BASE_URL": "https://api.heigit.org/openrouteservice",
    "OSRM_BASE_URL": "https://router.project-osrm.org",
    "OPEN_METEO_GEOCODE_URL": "https://geocoding-api.open-meteo.com/v1/search",
    "OPEN_METEO_FORECAST_URL": "https://api.open-meteo.com/v1/forecast",
    "ALLOWED_HOSTS": ["localhost", "127.0.0.1", "testserver"],
}

DEPARTURE = "2026-12-05T14:00:00+00:00"


class FakeResponse:
    def __init__(self, status_code: int, payload: dict | list):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def ors_feature(lon: float, meters: float, seconds: float) -> dict:
    return {
        "type": "Feature",
        "geometry": {
            "type": "LineString",
            "coordinates": [[lon, 32.0], [lon, 33.0]],
        },
        "properties": {
            "summary": {"distance": meters, "duration": seconds},
            "segments": [{"steps": [{"distance": meters, "duration": seconds}]}],
        },
    }


def three_routes() -> dict:
    return {
        "type": "FeatureCollection",
        "features": [
            ors_feature(-97.0, 160_000, 10_800),
            ors_feature(-96.0, 150_000, 7_200),
            ors_feature(-95.0, 140_000, 3_600),
        ],
    }


def constant_forecast(wind: float) -> dict:
    times = [f"2026-12-05T{hour:02d}:00" for hour in range(24)]
    count = len(times)
    return {
        "hourly": {
            "time": times,
            "wind_speed_10m": [wind] * count,
            "rain": [0.0] * count,
            "snowfall": [0.0] * count,
        }
    }


def varying_forecast() -> dict:
    times = [f"2026-12-05T{hour:02d}:00" for hour in range(24)]
    winds = []
    for hour in range(24):
        winds.append({14: 10.0, 15: 36.0, 16: 4.0}.get(hour, 8.0))
    return {
        "hourly": {
            "time": times,
            "wind_speed_10m": winds,
            "rain": [0.0] * 24,
            "snowfall": [0.0] * 24,
        }
    }


def forecast_response(params: dict, build) -> FakeResponse:
    lons = [float(value) for value in str(params["longitude"]).split(",") if value]
    bodies = [build(lon) for lon in lons]
    return FakeResponse(200, bodies if len(bodies) > 1 else bodies[0])


def geocode_payload(name: str) -> dict:
    places = {
        "Dallas, Texas": ("Dallas", "Texas", 32.78, -96.8),
        "Oklahoma City, Oklahoma": ("Oklahoma City", "Oklahoma", 35.47, -97.52),
    }
    if name not in places:
        return {"results": []}
    city, admin, lat, lon = places[name]
    return {"results": [{"name": city, "admin1": admin, "latitude": lat, "longitude": lon}]}


@override_settings(**SETTINGS)
class PlanApiTests(SimpleTestCase):
    def setUp(self):
        cache.clear()
        self.client = APIClient()

    @patch("routing.services.weather.requests.get")
    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    @patch("routing.services.geocoding.requests.get")
    def test_dry_short_trip_is_low_everywhere(self, geo_get, post, osrm_get, weather_get):
        def fake_get(url, **kwargs):
            if "geocoding-api" in url:
                return FakeResponse(200, geocode_payload(kwargs["params"]["name"]))
            if "forecast" in url:
                return forecast_response(kwargs["params"], lambda _lon: constant_forecast(0))
            raise AssertionError(url)

        geo_get.side_effect = fake_get
        weather_get.side_effect = fake_get
        post.return_value = FakeResponse(200, three_routes())

        response = self.client.post(
            "/api/plan",
            {
                "origin": "Dallas, Texas",
                "destination": "Oklahoma City, Oklahoma",
                "departure": DEPARTURE,
                "load_lb": 20000,
                "interval_miles": 25,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        self.assertEqual(len(body["routes"]), 3)
        osrm_get.assert_not_called()
        for route in body["routes"]:
            self.assertGreater(len(route["checkpoints"]), 1)
            self.assertTrue(all(point["risk"] == "low" for point in route["checkpoints"]))
            self.assertFalse(route["has_no_travel"])
        points = body["heatmap"]["points"]
        self.assertGreater(len(points), 0)
        self.assertLessEqual(len(points), 250)
        self.assertTrue(all(len(point["scores"]) == 49 for point in points))
        self.assertTrue(all(score == 0 for point in points for score in point["scores"]))
        cached = self.client.get("/api/heatmap", {"id": body["heatmap"]["id"]})
        self.assertEqual(cached.status_code, 200)
        self.assertEqual(cached.json()["points"], points)
        missing = self.client.get("/api/heatmap")
        self.assertEqual(missing.status_code, 400)

    @patch("routing.services.weather.requests.get")
    @patch("routing.services.routes.requests.post")
    @patch("routing.services.geocoding.requests.get")
    def test_load_rules_change_the_checkpoint_risk(self, geo_get, post, weather_get):
        wind = {"value": 36.0}

        def fake_get(url, **kwargs):
            if "geocoding-api" in url:
                return FakeResponse(200, geocode_payload(kwargs["params"]["name"]))
            if "forecast" in url:
                return forecast_response(kwargs["params"], lambda _lon: constant_forecast(wind["value"]))
            raise AssertionError(url)

        geo_get.side_effect = fake_get
        weather_get.side_effect = fake_get
        post.return_value = FakeResponse(200, three_routes())

        def risks_for(load):
            cache.clear()
            response = self.client.post(
                "/api/plan",
                {
                    "origin": "Dallas, Texas",
                    "destination": "Oklahoma City, Oklahoma",
                    "departure": DEPARTURE,
                    "load_lb": load,
                    "interval_miles": 25,
                },
                format="json",
            )
            self.assertEqual(response.status_code, 200, response.content)
            risks = {point["risk"] for route in response.json()["routes"] for point in route["checkpoints"]}
            return risks

        self.assertEqual(risks_for(35000), {"high"})
        self.assertEqual(risks_for(45000), {"severe"})
        wind["value"] = 46.0
        self.assertEqual(risks_for(35000), {"no_travel"})

    @patch("routing.services.weather.requests.get")
    @patch("routing.services.routes.requests.post")
    @patch("routing.services.geocoding.requests.get")
    def test_long_trip_recommendation_follows_the_strict_order(self, geo_get, post, weather_get):
        def wind_for_lon(lon: float) -> float:
            if abs(lon - (-95.0)) < 0.05:
                return 50.0
            if abs(lon - (-96.0)) < 0.05:
                return 36.0
            return 5.0

        def fake_get(url, **kwargs):
            if "geocoding-api" in url:
                return FakeResponse(200, geocode_payload(kwargs["params"]["name"]))
            if "forecast" in url:
                return forecast_response(
                    kwargs["params"],
                    lambda lon: constant_forecast(wind_for_lon(lon)),
                )
            raise AssertionError(url)

        geo_get.side_effect = fake_get
        weather_get.side_effect = fake_get
        post.return_value = FakeResponse(200, three_routes())

        response = self.client.post(
            "/api/plan",
            {
                "origin": "Dallas, Texas",
                "destination": "Oklahoma City, Oklahoma",
                "departure": DEPARTURE,
                "load_lb": 20000,
                "interval_miles": 25,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        body = response.json()
        by_id = {route["id"]: route for route in body["routes"]}
        self.assertEqual(body["recommended_route_id"], "route-1")
        self.assertGreater(by_id["route-3"]["miles_by_risk"]["severe"], 0)
        self.assertGreater(by_id["route-2"]["miles_by_risk"]["high"], 0)
        self.assertEqual(by_id["route-1"]["miles_by_risk"]["severe"], 0)
        self.assertEqual(by_id["route-1"]["miles_by_risk"]["high"], 0)
        self.assertIn("High", body["reason"])

    @patch("routing.services.weather.requests.get")
    @patch("routing.services.routes.requests.post")
    @patch("routing.services.geocoding.requests.get")
    def test_checkpoint_weather_uses_the_eta_hour(self, geo_get, post, weather_get):
        def fake_get(url, **kwargs):
            if "geocoding-api" in url:
                return FakeResponse(200, geocode_payload(kwargs["params"]["name"]))
            if "forecast" in url:
                return forecast_response(kwargs["params"], lambda _lon: varying_forecast())
            raise AssertionError(url)

        geo_get.side_effect = fake_get
        weather_get.side_effect = fake_get
        post.return_value = FakeResponse(
            200,
            {
                "type": "FeatureCollection",
                "features": [
                    ors_feature(-97.0, 111_000, 7_200),
                    ors_feature(-96.5, 112_000, 7_400),
                    ors_feature(-96.2, 113_000, 7_600),
                ],
            },
        )
        response = self.client.post(
            "/api/plan",
            {
                "origin": "Dallas, Texas",
                "destination": "Oklahoma City, Oklahoma",
                "departure": DEPARTURE,
                "load_lb": 10000,
                "interval_miles": 25,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 200, response.content)
        checkpoints = response.json()["routes"][0]["checkpoints"]
        departure = datetime.fromisoformat(DEPARTURE)
        self.assertEqual(checkpoints[0]["wind_mph"], 10.0)
        self.assertEqual(checkpoints[0]["eta"], departure.isoformat())
        later = next(point for point in checkpoints if point["mile"] >= 50)
        later_eta = datetime.fromisoformat(later["eta"])
        self.assertGreater(later_eta, departure)
        self.assertEqual(later["wind_mph"], 36.0)

    @patch("routing.services.geocoding.requests.get")
    def test_unknown_place_and_bad_input(self, geo_get):
        geo_get.return_value = FakeResponse(200, {"results": []})
        missing = self.client.post(
            "/api/plan",
            {
                "origin": "Nowhereville",
                "destination": "Oklahoma City, Oklahoma",
                "departure": DEPARTURE,
                "load_lb": 1000,
            },
            format="json",
        )
        self.assertEqual(missing.status_code, 400)
        self.assertIn("No US location found", missing.json()["detail"])

        naive = self.client.post(
            "/api/plan",
            {
                "origin": "Dallas, Texas",
                "destination": "Oklahoma City, Oklahoma",
                "departure": "2026-12-05T14:00:00",
                "load_lb": 1000,
                "interval_miles": 15,
            },
            format="json",
        )
        self.assertEqual(naive.status_code, 400)
        self.assertIn("timezone", naive.json()["departure"][0])

    @patch("routing.services.routes.requests.post")
    @patch("routing.services.geocoding.requests.get")
    def test_routing_rate_limit_is_returned(self, geo_get, post):
        geo_get.side_effect = lambda url, **kwargs: FakeResponse(
            200, geocode_payload(kwargs["params"]["name"])
        )
        post.return_value = FakeResponse(429, {})
        response = self.client.post(
            "/api/plan",
            {
                "origin": "Dallas, Texas",
                "destination": "Oklahoma City, Oklahoma",
                "departure": DEPARTURE,
                "load_lb": 1000,
            },
            format="json",
        )
        self.assertEqual(response.status_code, 429)
        self.assertIn("rate limit", response.json()["detail"])

    @patch("routing.services.geocoding.requests.get")
    def test_geocode_endpoint_returns_suggestions(self, geo_get):
        geo_get.return_value = FakeResponse(200, geocode_payload("Dallas, Texas"))
        response = self.client.get("/api/geocode", {"q": "Dallas"})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["results"][0]["label"], "Dallas, Texas")

        geo_get.reset_mock()
        empty = self.client.get("/api/geocode", {"q": "D"})
        self.assertEqual(empty.status_code, 200)
        self.assertEqual(empty.json()["results"], [])
        geo_get.assert_not_called()
