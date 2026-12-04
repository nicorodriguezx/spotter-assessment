from unittest.mock import patch

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services.geocoding import GeocodeError, geocode_one, search_places
from routing.services.routes import RoutingError, fetch_routes

SETTINGS = {
    "CACHES": {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}},
    "ORS_API_KEY": "test-key",
    "ORS_BASE_URL": "https://api.heigit.org/openrouteservice",
    "OSRM_BASE_URL": "https://router.project-osrm.org",
    "OPEN_METEO_GEOCODE_URL": "https://geocoding-api.open-meteo.com/v1/search",
}


class FakeResponse:
    def __init__(self, status_code: int, payload: dict):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload


def ors_feature(start: tuple[float, float], end: tuple[float, float], meters: float, seconds: float) -> dict:
    lon1, lat1 = start
    lon2, lat2 = end
    return {
        "type": "Feature",
        "geometry": {"type": "LineString", "coordinates": [[lon1, lat1], [lon2, lat2]]},
        "properties": {
            "summary": {"distance": meters, "duration": seconds},
            "segments": [
                {
                    "steps": [
                        {"distance": meters / 2, "duration": seconds / 2},
                        {"distance": meters / 2, "duration": seconds / 2},
                    ]
                }
            ],
        },
    }


def ors_collection(*features: dict) -> dict:
    return {"type": "FeatureCollection", "features": list(features)}


def osrm_route(start: tuple[float, float], end: tuple[float, float], meters: float, seconds: float) -> dict:
    lon1, lat1 = start
    lon2, lat2 = end
    return {
        "distance": meters,
        "duration": seconds,
        "geometry": {"type": "LineString", "coordinates": [[lon1, lat1], [lon2, lat2]]},
        "legs": [{"steps": [{"distance": meters, "duration": seconds}]}],
    }


@override_settings(**SETTINGS)
class GeocodingTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.services.geocoding.requests.get")
    def test_search_builds_city_state_labels(self, get):
        get.return_value = FakeResponse(
            200,
            {
                "results": [
                    {"name": "Dallas", "admin1": "Texas", "latitude": 32.78, "longitude": -96.8},
                    {"name": "Dallas", "admin1": "Georgia", "latitude": 34.0, "longitude": -84.0},
                ]
            },
        )
        places = search_places("Dallas")
        self.assertEqual([place.label for place in places], ["Dallas, Texas", "Dallas, Georgia"])
        self.assertEqual(places[0].lat, 32.78)
        params = get.call_args.kwargs["params"]
        self.assertEqual(params["countryCode"], "US")
        self.assertEqual(params["count"], 5)

    @patch("routing.services.geocoding.requests.get")
    def test_short_query_does_not_call_the_api(self, get):
        self.assertEqual(search_places("D"), [])
        get.assert_not_called()

    @patch("routing.services.geocoding.requests.get")
    def test_no_match_is_a_clear_error(self, get):
        get.return_value = FakeResponse(200, {"results": []})
        with self.assertRaises(GeocodeError) as caught:
            geocode_one("Zzzzz")
        self.assertIn("No US location found", str(caught.exception))

    @patch("routing.services.geocoding.requests.get")
    def test_rate_limit(self, get):
        get.return_value = FakeResponse(429, {})
        with self.assertRaises(GeocodeError) as caught:
            search_places("Dallas")
        self.assertEqual(caught.exception.status, 429)
        self.assertIn("rate limited", str(caught.exception))

    @patch("routing.services.geocoding.requests.get")
    def test_results_are_cached(self, get):
        get.return_value = FakeResponse(
            200,
            {"results": [{"name": "Austin", "admin1": "Texas", "latitude": 30.27, "longitude": -97.74}]},
        )
        search_places("Austin")
        search_places("Austin")
        self.assertEqual(get.call_count, 1)


@override_settings(**SETTINGS)
class RouteTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_three_ors_routes_do_not_call_osrm(self, post, get):
        post.return_value = FakeResponse(
            200,
            ors_collection(
                ors_feature((-96.8, 32.78), (-96.9, 32.9), 20_000, 1200),
                ors_feature((-96.8, 32.78), (-96.5, 33.1), 24_000, 1500),
                ors_feature((-96.8, 32.78), (-97.2, 32.4), 28_000, 1700),
            ),
        )
        result = fetch_routes(32.78, -96.8, 32.9, -96.9)
        self.assertEqual(len(result.routes), 3)
        self.assertTrue(all(route.provider == "ors" for route in result.routes))
        self.assertIn("driving-hgv", result.note)
        get.assert_not_called()
        self.assertEqual(post.call_args.kwargs["headers"]["Authorization"], "test-key")
        self.assertIn("/v2/directions/driving-hgv/geojson", post.call_args.args[0])
        self.assertEqual(post.call_args.kwargs["json"]["alternative_routes"]["target_count"], 3)

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_alternative_limit_falls_back_to_one_hgv_route_plus_osrm(self, post, get):
        post.side_effect = [
            FakeResponse(400, {"error": {"message": "Distance of alternative routes exceeds the limit."}}),
            FakeResponse(
                200,
                ors_collection(ors_feature((-104.9, 39.7), (-105.0, 40.0), 160_000, 7_200)),
            ),
        ]
        get.return_value = FakeResponse(
            200,
            {
                "code": "Ok",
                "routes": [
                    osrm_route((-104.9, 39.7), (-105.2, 40.2), 170_000, 7_500),
                    osrm_route((-104.9, 39.7), (-104.4, 40.3), 180_000, 8_000),
                ],
            },
        )
        result = fetch_routes(39.7, -104.9, 40.0, -105.0)
        self.assertEqual([route.provider for route in result.routes], ["ors", "osrm", "osrm"])
        self.assertIn("100 km", result.note)
        self.assertEqual(post.call_count, 2)
        self.assertNotIn("alternative_routes", post.call_args_list[1].kwargs["json"])

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_rate_limit_is_explicit_and_does_not_retry(self, post, get):
        post.return_value = FakeResponse(429, {})
        with self.assertRaises(RoutingError) as caught:
            fetch_routes(41.8, -87.6, 41.9, -87.7)
        self.assertEqual(caught.exception.status, 429)
        self.assertIn("2,000", str(caught.exception))
        self.assertNotIn("test-key", str(caught.exception))
        self.assertEqual(post.call_count, 1)
        get.assert_not_called()

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_no_route_from_either_provider(self, post, get):
        post.side_effect = [
            FakeResponse(400, {"error": {"message": "Could not find point"}}),
            FakeResponse(404, {"error": {"message": "Route could not be found"}}),
        ]
        get.return_value = FakeResponse(200, {"code": "NoRoute", "routes": []})
        with self.assertRaises(RoutingError) as caught:
            fetch_routes(44.0, -100.0, 44.2, -100.2)
        self.assertIn("No", str(caught.exception))

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_duplicate_osrm_geometry_is_dropped(self, post, get):
        shared = ors_feature((-93.2, 44.9), (-93.1, 45.0), 30_000, 1800)
        post.side_effect = [
            FakeResponse(400, {"error": {"message": "limit"}}),
            FakeResponse(200, ors_collection(shared)),
        ]
        get.return_value = FakeResponse(
            200,
            {"code": "Ok", "routes": [osrm_route((-93.2, 44.9), (-93.1, 45.0), 30_000, 1800)]},
        )
        result = fetch_routes(44.9, -93.2, 45.0, -93.1)
        self.assertEqual(len(result.routes), 1)
        self.assertIn("Only 1 distinct route", result.note)

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_successful_routes_are_cached(self, post, get):
        post.return_value = FakeResponse(
            200,
            ors_collection(
                ors_feature((-90.1, 29.9), (-90.2, 30.1), 10_000, 600),
                ors_feature((-90.1, 29.9), (-90.4, 30.2), 12_000, 700),
                ors_feature((-90.1, 29.9), (-89.8, 30.3), 14_000, 800),
            ),
        )
        fetch_routes(29.9, -90.1, 30.1, -90.2)
        fetch_routes(29.9, -90.1, 30.1, -90.2)
        self.assertEqual(post.call_count, 1)
        get.assert_not_called()

    @patch("routing.services.routes.requests.get")
    @patch("routing.services.routes.requests.post")
    def test_rejected_key_falls_back_to_osrm(self, post, get):
        post.return_value = FakeResponse(403, {"error": "Access to this API has been disallowed"})
        get.return_value = FakeResponse(
            200,
            {
                "code": "Ok",
                "routes": [
                    osrm_route((-96.8, 32.78), (-97.3, 32.75), 50_000, 3_000),
                    osrm_route((-96.8, 32.78), (-97.1, 32.6), 55_000, 3_200),
                    osrm_route((-96.8, 32.78), (-97.5, 32.9), 60_000, 3_400),
                ],
            },
        )
        result = fetch_routes(32.78, -96.8, 32.75, -97.3)
        self.assertTrue(all(route.provider == "osrm" for route in result.routes))
        self.assertIn("rejected the API key", result.note)
        self.assertEqual(post.call_count, 1)

    @patch("routing.services.routes.requests.post")
    def test_missing_api_key(self, post):
        with override_settings(ORS_API_KEY=""):
            with self.assertRaises(RoutingError) as caught:
                fetch_routes(32.0, -96.0, 33.0, -97.0)
        self.assertIn("ORS_API_KEY", str(caught.exception))
        post.assert_not_called()
