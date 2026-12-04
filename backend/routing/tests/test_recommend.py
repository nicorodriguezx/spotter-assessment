from django.test import SimpleTestCase

from routing.services.recommend import ScoredRoute, average_risk, miles_by_risk, recommend


def route(route_id: str, **miles: float) -> ScoredRoute:
    totals = {
        "low": miles.get("low", 0.0),
        "moderate": miles.get("moderate", 0.0),
        "high": miles.get("high", 0.0),
        "severe": miles.get("severe", 0.0),
        "no_travel": miles.get("no_travel", 0.0),
    }
    return ScoredRoute(
        id=route_id,
        miles_by_risk=totals,
        avg_risk=miles.get("avg", average_risk(totals)),
        duration_min=miles.get("duration", 100),
    )


class MileAttributionTests(SimpleTestCase):
    def test_each_segment_is_split_in_half(self):
        miles = miles_by_risk([(0, "low"), (25, "high"), (60, "low")])
        self.assertAlmostEqual(miles["low"], 30)
        self.assertAlmostEqual(miles["high"], 30)
        self.assertAlmostEqual(sum(miles.values()), 60)

    def test_short_final_segment_is_still_split(self):
        miles = miles_by_risk([(0, "moderate"), (10, "severe")])
        self.assertAlmostEqual(miles["moderate"], 5)
        self.assertAlmostEqual(miles["severe"], 5)

    def test_average_is_distance_weighted(self):
        miles = {"low": 10, "moderate": 0, "high": 10, "severe": 0, "no_travel": 0}
        self.assertAlmostEqual(average_risk(miles), 1.0)
        self.assertAlmostEqual(average_risk({level: 0 for level in miles}), 0.0)


class RankingTests(SimpleTestCase):
    def test_fewest_severe_miles_wins_before_high_miles_or_time(self):
        winner_id, reason = recommend(
            [
                route("long-clean", severe=0, high=40, duration=200),
                route("short-severe", severe=10, high=0, duration=90),
            ]
        )
        self.assertEqual(winner_id, "long-clean")
        self.assertIn("Severe", reason)

    def test_fewest_high_miles_is_the_next_tie_break(self):
        winner_id, reason = recommend(
            [
                route("more-high", high=20, avg=0.2, duration=80),
                route("less-high", high=5, avg=1.5, duration=200),
            ]
        )
        self.assertEqual(winner_id, "less-high")
        self.assertIn("High", reason)

    def test_lowest_average_risk_is_the_next_tie_break(self):
        winner_id, reason = recommend(
            [
                route("riskier", avg=1.2, duration=80),
                route("calmer", avg=0.4, duration=200),
            ]
        )
        self.assertEqual(winner_id, "calmer")
        self.assertIn("average risk", reason)

    def test_shortest_time_decides_a_weather_tie(self):
        winner_id, reason = recommend(
            [
                route("slower", low=50, avg=0.0, duration=140),
                route("faster", low=50, avg=0.0, duration=100),
            ]
        )
        self.assertEqual(winner_id, "faster")
        self.assertIn("shortest travel time", reason)

    def test_any_no_travel_miles_lose_to_a_route_without_them(self):
        winner_id, reason = recommend(
            [
                route("blocked-but-fast", no_travel=8, severe=0, duration=50),
                route("open-but-severe", no_travel=0, severe=40, duration=300),
            ]
        )
        self.assertEqual(winner_id, "open-but-severe")
        self.assertIn("No Travel", reason)

    def test_when_every_route_has_no_travel_severe_miles_still_decide(self):
        winner_id, _reason = recommend(
            [
                route("less-blocked-more-severe", no_travel=1, severe=20),
                route("more-blocked-less-severe", no_travel=15, severe=2),
            ]
        )
        self.assertEqual(winner_id, "more-blocked-less-severe")
