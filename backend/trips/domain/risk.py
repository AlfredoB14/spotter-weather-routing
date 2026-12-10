"""Weather risk rules from the assessment brief, as pure functions.

Threshold table (brief):

    Condition  Low        Moderate   High       Severe     No Travel
    Wind       <25 mph    25-34      35-44      45-54      >=55 mph
    Rain       <0.10 in/h 0.10-0.25  0.25-0.50  0.50-1.00  >1.00
    Snow       <0.5 in/h  0.5-1.0    1.0-2.0    2.0-3.0    >3.0

The table's ranges touch (0.25 appears under Moderate and High) and wind is
given in whole mph while forecasts are decimals. To make every value map to
exactly one level, each band is half-open: the lower bound is inclusive and
the upper bound exclusive, e.g. wind 34.9 -> Moderate, 35.0 -> High, and
rain 0.25 -> High. The only closed upper bound is Severe for rain and snow,
because No Travel is written as strictly greater (">1.00", ">3.0"): exactly
1.00 in/h of rain or 3.0 in/h of snow is Severe.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from enum import IntEnum

# Forecast values carry float noise (e.g. 0.1 + 0.15 == 0.25000000000000006).
# Rounding to this many decimals before comparing keeps boundaries exact.
_COMPARE_DECIMALS = 6


class RiskLevel(IntEnum):
    """Risk levels; the integer value is the score used for averages."""

    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def code(self) -> str:
        """Stable identifier used by the API, e.g. ``"no_travel"``."""
        return self.name.lower()

    @property
    def label(self) -> str:
        """Human-readable name, e.g. ``"No Travel"``."""
        return self.name.replace("_", " ").title()


@dataclass(frozen=True)
class Scale:
    """Lower bounds of each level above Low for one weather variable."""

    name: str
    unit: str
    moderate: float
    high: float
    severe: float
    no_travel: float
    no_travel_inclusive: bool

    def classify(self, value: float) -> RiskLevel:
        value = _validated(value, self.name)
        if value > self.no_travel or (self.no_travel_inclusive and value == self.no_travel):
            return RiskLevel.NO_TRAVEL
        if value >= self.severe:
            return RiskLevel.SEVERE
        if value >= self.high:
            return RiskLevel.HIGH
        if value >= self.moderate:
            return RiskLevel.MODERATE
        return RiskLevel.LOW


WIND_MPH = Scale("wind", "mph", 25, 35, 45, 55, no_travel_inclusive=True)
RAIN_IN_HR = Scale("rain", "in/hr", 0.10, 0.25, 0.50, 1.00, no_travel_inclusive=False)
SNOW_IN_HR = Scale("snow", "in/hr", 0.5, 1.0, 2.0, 3.0, no_travel_inclusive=False)

# Load rules (brief). Heavier loads escalate wind risk; ">" is strict, so a
# load of exactly 30,000 or 40,000 lb does not escalate. Wind >= 55 mph is
# already No Travel for any load through WIND_MPH.
HEAVY_LOAD_NO_TRAVEL_LB = 30_000  # 45-54 mph and load > 30,000 lb -> No Travel
HEAVY_LOAD_SEVERE_LB = 40_000  # 35-44 mph and load > 40,000 lb -> Severe


@dataclass(frozen=True)
class WindRisk:
    level: RiskLevel
    base_level: RiskLevel
    """Level from wind speed alone, before load rules."""
    escalated_by_load: bool


def wind_risk(wind_mph: float, load_lb: float) -> WindRisk:
    """Classify wind for a given load weight, applying the brief's load rules."""
    load_lb = _validated(load_lb, "load")
    base = WIND_MPH.classify(wind_mph)
    level = base
    if base is RiskLevel.SEVERE and load_lb > HEAVY_LOAD_NO_TRAVEL_LB:
        level = RiskLevel.NO_TRAVEL
    elif base is RiskLevel.HIGH and load_lb > HEAVY_LOAD_SEVERE_LB:
        level = RiskLevel.SEVERE
    return WindRisk(level=level, base_level=base, escalated_by_load=level is not base)


def _validated(value: float, name: str) -> float:
    if math.isnan(value) or value < 0:
        raise ValueError(f"{name} must be a non-negative number, got {value!r}")
    return round(value, _COMPARE_DECIMALS)
