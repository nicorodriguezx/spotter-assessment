"""Weather and load risk for one checkpoint.

Band edges are half-open, except the top of the Severe rain and snow bands,
which the table includes:

- Wind mph: <25 Low, >=25 and <35 Moderate, >=35 and <45 High,
  >=45 and <55 Severe, >=55 No Travel.
- Rain in/hr: <0.10, >=0.10 and <0.25, >=0.25 and <0.50,
  >=0.50 and <=1.00, >1.00.
- Snow in/hr: <0.5, >=0.5 and <1.0, >=1.0 and <2.0, >=2.0 and <=3.0, >3.0.

Load rules replace the wind class only. Exactly 30,000 lb and exactly
40,000 lb do not cross those limits. Checkpoint risk is the worst class
among wind (after the load rules), rain, and snow.
"""

from enum import IntEnum


class RiskLevel(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return self.name.lower()


RISK_LABELS = tuple(level.label for level in RiskLevel)
WIND_NO_TRAVEL_MPH = 55
HEAVY_LOAD_LB = 30_000
VERY_HEAVY_LOAD_LB = 40_000


def classify_wind(mph: float) -> RiskLevel:
    if mph < 25:
        return RiskLevel.LOW
    if mph < 35:
        return RiskLevel.MODERATE
    if mph < 45:
        return RiskLevel.HIGH
    if mph < WIND_NO_TRAVEL_MPH:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def classify_rain(inches_per_hour: float) -> RiskLevel:
    if inches_per_hour < 0.10:
        return RiskLevel.LOW
    if inches_per_hour < 0.25:
        return RiskLevel.MODERATE
    if inches_per_hour < 0.50:
        return RiskLevel.HIGH
    if inches_per_hour <= 1.00:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def classify_snow(inches_per_hour: float) -> RiskLevel:
    if inches_per_hour < 0.5:
        return RiskLevel.LOW
    if inches_per_hour < 1.0:
        return RiskLevel.MODERATE
    if inches_per_hour < 2.0:
        return RiskLevel.HIGH
    if inches_per_hour <= 3.0:
        return RiskLevel.SEVERE
    return RiskLevel.NO_TRAVEL


def apply_load_to_wind(wind_mph: float, load_lb: float) -> RiskLevel:
    """Classify wind, then apply the load overrides."""
    if wind_mph >= WIND_NO_TRAVEL_MPH:
        return RiskLevel.NO_TRAVEL
    if 45 <= wind_mph < WIND_NO_TRAVEL_MPH and load_lb > HEAVY_LOAD_LB:
        return RiskLevel.NO_TRAVEL
    if 35 <= wind_mph < 45 and load_lb > VERY_HEAVY_LOAD_LB:
        return RiskLevel.SEVERE
    return classify_wind(wind_mph)


def checkpoint_risk(
    wind_mph: float | None,
    rain_in_hr: float | None,
    snow_in_hr: float | None,
    load_lb: float,
) -> RiskLevel:
    """Worst condition at one checkpoint. Missing values are left out."""
    levels: list[RiskLevel] = []
    if wind_mph is not None:
        levels.append(apply_load_to_wind(wind_mph, load_lb))
    if rain_in_hr is not None:
        levels.append(classify_rain(rain_in_hr))
    if snow_in_hr is not None:
        levels.append(classify_snow(snow_in_hr))
    if not levels:
        raise ValueError("At least one weather value is required")
    return max(levels)
