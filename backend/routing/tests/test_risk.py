from django.test import SimpleTestCase

from routing.services.risk import (
    RiskLevel,
    apply_load_to_wind,
    checkpoint_risk,
    classify_rain,
    classify_snow,
    classify_wind,
)


class WindBandsTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, RiskLevel.LOW),
            (24.999, RiskLevel.LOW),
            (25, RiskLevel.MODERATE),
            (34.999, RiskLevel.MODERATE),
            (35, RiskLevel.HIGH),
            (44.999, RiskLevel.HIGH),
            (45, RiskLevel.SEVERE),
            (54.999, RiskLevel.SEVERE),
            (55, RiskLevel.NO_TRAVEL),
            (80, RiskLevel.NO_TRAVEL),
        ]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(classify_wind(mph), expected)


class RainBandsTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, RiskLevel.LOW),
            (0.0999, RiskLevel.LOW),
            (0.10, RiskLevel.MODERATE),
            (0.2499, RiskLevel.MODERATE),
            (0.25, RiskLevel.HIGH),
            (0.4999, RiskLevel.HIGH),
            (0.50, RiskLevel.SEVERE),
            (1.00, RiskLevel.SEVERE),
            (1.0001, RiskLevel.NO_TRAVEL),
        ]
        for inches, expected in cases:
            with self.subTest(inches=inches):
                self.assertEqual(classify_rain(inches), expected)


class SnowBandsTests(SimpleTestCase):
    def test_boundaries(self):
        cases = [
            (0, RiskLevel.LOW),
            (0.4999, RiskLevel.LOW),
            (0.5, RiskLevel.MODERATE),
            (0.9999, RiskLevel.MODERATE),
            (1.0, RiskLevel.HIGH),
            (1.9999, RiskLevel.HIGH),
            (2.0, RiskLevel.SEVERE),
            (3.0, RiskLevel.SEVERE),
            (3.0001, RiskLevel.NO_TRAVEL),
        ]
        for inches, expected in cases:
            with self.subTest(inches=inches):
                self.assertEqual(classify_snow(inches), expected)


class LoadRuleTests(SimpleTestCase):
    def test_wind_at_or_above_55_is_no_travel_for_any_load(self):
        self.assertEqual(apply_load_to_wind(55, 0), RiskLevel.NO_TRAVEL)
        self.assertEqual(apply_load_to_wind(70, 10_000), RiskLevel.NO_TRAVEL)

    def test_45_to_54_mph_only_above_30000_lb_is_no_travel(self):
        self.assertEqual(apply_load_to_wind(45, 30_000), RiskLevel.SEVERE)
        self.assertEqual(apply_load_to_wind(46, 30_000), RiskLevel.SEVERE)
        self.assertEqual(apply_load_to_wind(54.999, 30_000), RiskLevel.SEVERE)
        self.assertEqual(apply_load_to_wind(45, 30_000.01), RiskLevel.NO_TRAVEL)
        self.assertEqual(apply_load_to_wind(46, 35_000), RiskLevel.NO_TRAVEL)

    def test_35_to_44_mph_only_above_40000_lb_is_severe(self):
        self.assertEqual(apply_load_to_wind(35, 40_000), RiskLevel.HIGH)
        self.assertEqual(apply_load_to_wind(36, 40_000), RiskLevel.HIGH)
        self.assertEqual(apply_load_to_wind(44.999, 40_000), RiskLevel.HIGH)
        self.assertEqual(apply_load_to_wind(35, 40_000.01), RiskLevel.SEVERE)
        self.assertEqual(apply_load_to_wind(36, 45_000), RiskLevel.SEVERE)

    def test_load_does_not_change_wind_outside_those_bands(self):
        self.assertEqual(apply_load_to_wind(34.999, 80_000), RiskLevel.MODERATE)
        self.assertEqual(apply_load_to_wind(25, 80_000), RiskLevel.MODERATE)


class CheckpointRiskTests(SimpleTestCase):
    def test_scenario_b_load_and_wind(self):
        self.assertEqual(checkpoint_risk(36, 0, 0, 35_000), RiskLevel.HIGH)
        self.assertEqual(checkpoint_risk(36, 0, 0, 45_000), RiskLevel.SEVERE)
        self.assertEqual(checkpoint_risk(46, 0, 0, 35_000), RiskLevel.NO_TRAVEL)

    def test_worst_condition_wins(self):
        self.assertEqual(checkpoint_risk(10, 0.3, 0, 10_000), RiskLevel.HIGH)
        self.assertEqual(checkpoint_risk(10, 0, 3.5, 10_000), RiskLevel.NO_TRAVEL)
        self.assertEqual(
            checkpoint_risk(36, 1.5, 0, 45_000),
            RiskLevel.NO_TRAVEL,
        )

    def test_missing_values_are_ignored(self):
        self.assertEqual(checkpoint_risk(None, 0.1, None, 10_000), RiskLevel.MODERATE)

    def test_all_missing_is_an_error(self):
        with self.assertRaises(ValueError):
            checkpoint_risk(None, None, None, 10_000)
