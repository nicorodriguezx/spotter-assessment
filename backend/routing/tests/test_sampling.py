from datetime import datetime, timedelta, timezone

from django.test import SimpleTestCase

from routing.services.sampling import Step, polyline_length_mi, sample_checkpoints, sample_corridor

DEPARTURE = datetime(2026, 12, 5, 14, 0, tzinfo=timezone.utc)


def _north_line(start_lat: float, degrees: float, segments: int = 8) -> list[tuple[float, float]]:
    """A meridian line. One degree of latitude is about 69.1 miles."""
    return [(start_lat + degrees * index / segments, -97.0) for index in range(segments + 1)]


class PolylineLengthTests(SimpleTestCase):
    def test_one_degree_of_latitude_is_about_69_miles(self):
        length = polyline_length_mi([(40.0, -97.0), (41.0, -97.0)])
        self.assertAlmostEqual(length, 69.09, delta=0.05)

    def test_empty_and_single_point_have_no_length(self):
        self.assertEqual(polyline_length_mi([]), 0)
        self.assertEqual(polyline_length_mi([(40.0, -97.0)]), 0)


class SamplingTests(SimpleTestCase):
    def test_spacing_and_destination_on_a_long_line(self):
        points = _north_line(40.0, 2.0)
        total = polyline_length_mi(points)
        samples = sample_checkpoints(
            points,
            total_duration_min=120,
            interval_miles=25,
            departure=DEPARTURE,
        )
        self.assertGreater(total, 100)
        self.assertEqual(samples[0].mile, 0)
        self.assertEqual(samples[0].eta, DEPARTURE)
        self.assertAlmostEqual(samples[-1].mile, total, places=4)
        self.assertEqual((samples[-1].lat, samples[-1].lon), points[-1])
        gaps = [right.mile - left.mile for left, right in zip(samples, samples[1:])]
        for gap in gaps[:-1]:
            self.assertAlmostEqual(gap, 25, places=4)
        self.assertLessEqual(gaps[-1], 25)
        self.assertGreater(gaps[-1], 0)

    def test_route_shorter_than_the_interval_keeps_both_ends(self):
        points = [(40.0, -97.0), (40.05, -97.0)]
        samples = sample_checkpoints(
            points,
            total_duration_min=15,
            interval_miles=25,
            departure=DEPARTURE,
        )
        self.assertEqual(len(samples), 2)
        self.assertEqual((samples[-1].lat, samples[-1].lon), points[-1])

    def test_exact_interval_does_not_duplicate_the_destination(self):
        points = [(40.0, -97.0), (41.0, -97.0)]
        length = polyline_length_mi(points)
        samples = sample_checkpoints(
            points,
            total_duration_min=60,
            interval_miles=length,
            departure=DEPARTURE,
        )
        self.assertEqual(len(samples), 2)
        self.assertAlmostEqual(samples[-1].mile, length, places=4)

    def test_eta_follows_cumulative_duration_not_a_flat_clock(self):
        points = [(40.0, -97.0), (41.0, -97.0)]
        length = polyline_length_mi(points)
        samples = sample_checkpoints(
            points,
            total_duration_min=100,
            interval_miles=length / 2,
            departure=DEPARTURE,
            steps=[
                Step(distance_mi=length / 2, duration_min=10),
                Step(distance_mi=length / 2, duration_min=90),
            ],
        )
        self.assertEqual(len(samples), 3)
        self.assertAlmostEqual(samples[1].duration_min, 10, places=4)
        self.assertEqual(samples[1].eta, DEPARTURE + timedelta(minutes=10))
        self.assertAlmostEqual(samples[-1].duration_min, 100, places=4)
        self.assertEqual(samples[-1].eta, DEPARTURE + timedelta(minutes=100))

    def test_without_steps_time_is_proportional_to_distance(self):
        points = [(40.0, -97.0), (41.0, -97.0)]
        length = polyline_length_mi(points)
        samples = sample_checkpoints(
            points,
            total_duration_min=80,
            interval_miles=length / 2,
            departure=DEPARTURE,
        )
        self.assertAlmostEqual(samples[1].duration_min, 40, places=4)
        self.assertEqual(samples[1].eta, DEPARTURE + timedelta(minutes=40))


class CorridorTests(SimpleTestCase):
    def test_buffer_points_leave_the_centerline_and_stay_under_the_cap(self):
        line = [(40.0 + index, -100.0) for index in range(11)]
        points = sample_corridor([line], spacing_mi=5, offset_mi=8, cap=250)
        self.assertLessEqual(len(points), 250)
        self.assertGreater(len(points), 10)
        self.assertTrue(any(abs(lon + 100.0) > 0.05 for _lat, lon in points))

    def test_long_corridor_is_capped(self):
        line = [(25.0 + index * 0.5, -100.0) for index in range(40)]
        points = sample_corridor([line], spacing_mi=2, offset_mi=8, cap=30)
        self.assertEqual(len(points), 30)
