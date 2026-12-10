import math

import pytest

from trips.domain.risk import (
    RAIN_IN_HR,
    SNOW_IN_HR,
    WIND_MPH,
    Conditions,
    RiskLevel,
    assess,
    wind_risk,
)

LOW, MODERATE, HIGH, SEVERE, NO_TRAVEL = (
    RiskLevel.LOW,
    RiskLevel.MODERATE,
    RiskLevel.HIGH,
    RiskLevel.SEVERE,
    RiskLevel.NO_TRAVEL,
)


class TestRiskLevel:
    def test_scores_go_from_zero_to_four(self) -> None:
        assert [int(level) for level in RiskLevel] == [0, 1, 2, 3, 4]

    def test_codes_and_labels_match_the_api_contract(self) -> None:
        assert [level.code for level in RiskLevel] == [
            "low",
            "moderate",
            "high",
            "severe",
            "no_travel",
        ]
        assert NO_TRAVEL.label == "No Travel"


class TestWindThresholds:
    @pytest.mark.parametrize(
        ("mph", "expected"),
        [
            (0, LOW),
            (24.99, LOW),
            (25, MODERATE),
            (34.99, MODERATE),  # decimals between the brief's 34 and 35 stay Moderate
            (35, HIGH),
            (44.99, HIGH),
            (45, SEVERE),
            (54.99, SEVERE),
            (55, NO_TRAVEL),  # ">=55 mph" is inclusive
            (80, NO_TRAVEL),
        ],
    )
    def test_classifies_each_band_with_half_open_bounds(self, mph: float, expected) -> None:
        assert WIND_MPH.classify(mph) is expected


class TestRainThresholds:
    @pytest.mark.parametrize(
        ("in_hr", "expected"),
        [
            (0, LOW),
            (0.0999, LOW),
            (0.10, MODERATE),
            (0.2499, MODERATE),
            (0.25, HIGH),  # listed under both Moderate and High: lower bound wins
            (0.4999, HIGH),
            (0.50, SEVERE),
            (1.00, SEVERE),  # No Travel is strictly ">1.00"
            (1.0001, NO_TRAVEL),
            (3, NO_TRAVEL),
        ],
    )
    def test_classifies_each_band(self, in_hr: float, expected) -> None:
        assert RAIN_IN_HR.classify(in_hr) is expected

    @pytest.mark.parametrize(
        ("noisy_value", "boundary", "expected"),
        [
            (0.3 - 0.2, 0.10, MODERATE),  # 0.09999999999999998
            (0.7 - 0.2, 0.50, SEVERE),  # 0.49999999999999994
        ],
    )
    def test_float_noise_just_below_a_boundary_does_not_drop_a_level(
        self, noisy_value: float, boundary: float, expected
    ) -> None:
        assert noisy_value < boundary
        assert RAIN_IN_HR.classify(noisy_value) is expected


class TestSnowThresholds:
    @pytest.mark.parametrize(
        ("in_hr", "expected"),
        [
            (0, LOW),
            (0.49, LOW),
            (0.5, MODERATE),
            (0.99, MODERATE),
            (1.0, HIGH),
            (1.99, HIGH),
            (2.0, SEVERE),
            (3.0, SEVERE),  # No Travel is strictly ">3.0"
            (3.01, NO_TRAVEL),
        ],
    )
    def test_classifies_each_band(self, in_hr: float, expected) -> None:
        assert SNOW_IN_HR.classify(in_hr) is expected


@pytest.mark.parametrize("scale", [WIND_MPH, RAIN_IN_HR, SNOW_IN_HR], ids=lambda s: s.name)
@pytest.mark.parametrize("bad_value", [-0.01, math.nan])
def test_rejects_negative_or_missing_values(scale, bad_value: float) -> None:
    with pytest.raises(ValueError, match=scale.name):
        scale.classify(bad_value)


class TestLoadRules:
    @pytest.mark.parametrize(
        ("mph", "load_lb", "expected", "escalated"),
        [
            # >= 55 mph is No Travel for any load
            (55, 0, NO_TRAVEL, False),
            (70, 80_000, NO_TRAVEL, False),
            # 45-54 mph: No Travel only when load > 30,000 lb
            (45, 30_000, SEVERE, False),
            (45, 30_001, NO_TRAVEL, True),
            (54.99, 30_000.5, NO_TRAVEL, True),
            # 35-44 mph: Severe only when load > 40,000 lb
            (35, 40_000, HIGH, False),
            (35, 40_001, SEVERE, True),
            (44.99, 80_000, SEVERE, True),
            # Below 35 mph the load never escalates
            (34.99, 80_000, MODERATE, False),
            (10, 80_000, LOW, False),
        ],
    )
    def test_heavy_loads_escalate_wind_risk(
        self, mph: float, load_lb: float, expected, escalated: bool
    ) -> None:
        result = wind_risk(mph, load_lb)

        assert result.level is expected
        assert result.escalated_by_load is escalated
        assert result.base_level is WIND_MPH.classify(mph)

    def test_rejects_negative_load(self) -> None:
        with pytest.raises(ValueError, match="load"):
            wind_risk(40, -1)


class TestAssess:
    def test_calm_weather_is_low_with_no_reasons(self) -> None:
        result = assess(Conditions(wind_mph=8, rain_in_hr=0, snow_in_hr=0), load_lb=20_000)

        assert result.level is LOW
        assert result.reasons == ()
        assert 0 <= result.index < 1

    def test_level_is_the_worst_factor_and_only_drivers_are_explained(self) -> None:
        result = assess(Conditions(wind_mph=28, rain_in_hr=0.3, snow_in_hr=0), load_lb=20_000)

        assert (result.wind.level, result.rain, result.snow) == (MODERATE, HIGH, LOW)
        assert result.level is HIGH
        assert result.reasons == ("Rain 0.3 in/hr → High",)

    def test_ties_explain_every_driver(self) -> None:
        result = assess(Conditions(wind_mph=46, rain_in_hr=0, snow_in_hr=2.5), load_lb=10_000)

        assert result.level is SEVERE
        assert result.reasons == ("Wind 46 mph → Severe", "Snow 2.5 in/hr → Severe")

    def test_load_escalation_is_explained_with_the_rule_that_fired(self) -> None:
        result = assess(Conditions(wind_mph=47.25, rain_in_hr=0, snow_in_hr=0), load_lb=35_000)

        assert result.level is NO_TRAVEL
        assert result.reasons == ("Wind 47 mph with a 35,000 lb load (over 30,000 lb) → No Travel",)

    @pytest.mark.parametrize(
        ("conditions", "reason"),
        [
            (Conditions(34.96, 0, 0), "Wind 34.96 mph → Moderate"),  # not "35 mph"
            (Conditions(0, 0.249, 0), "Rain 0.249 in/hr → Moderate"),  # not "0.25"
            (Conditions(0, 1.0004, 0), "Rain 1.0004 in/hr → No Travel"),  # not "1"
            (Conditions(0, 0, 1.96), "Snow 1.96 in/hr → High"),  # not "2"
            (Conditions(0, 0.3, 0), "Rain 0.3 in/hr → High"),
        ],
    )
    def test_reason_values_are_never_rounded_across_a_threshold(
        self, conditions: Conditions, reason: str
    ) -> None:
        assert assess(conditions, load_lb=0).reasons == (reason,)


class TestRiskIndex:
    WINDS = (0, 12.5, 24.99, 25, 30, 35, 40, 44.99, 45, 50, 54.99, 55, 70)
    RAINS = (0, 0.05, 0.1, 0.2, 0.25, 0.4, 0.5, 0.9, 1.0, 1.2)
    SNOWS = (0, 0.3, 0.5, 1.0, 1.5, 2.0, 3.0, 3.5)
    LOADS = (0, 30_000, 30_001, 40_001)

    def test_floor_of_index_is_always_the_level(self) -> None:
        for wind in self.WINDS:
            for rain in self.RAINS:
                for snow in self.SNOWS:
                    for load in self.LOADS:
                        result = assess(Conditions(wind, rain, snow), load)
                        assert 0 <= result.index <= 4
                        assert math.floor(result.index) == result.level, (wind, rain, snow, load)

    @pytest.mark.parametrize("variable", ["wind_mph", "rain_in_hr", "snow_in_hr"])
    def test_index_never_decreases_as_weather_worsens(self, variable: str) -> None:
        values = {"wind_mph": self.WINDS, "rain_in_hr": self.RAINS, "snow_in_hr": self.SNOWS}
        base = {"wind_mph": 10.0, "rain_in_hr": 0.0, "snow_in_hr": 0.0}
        indices = [
            assess(Conditions(**{**base, variable: value}), load_lb=45_000).index
            for value in values[variable]
        ]
        assert indices == sorted(indices)

    def test_exactly_one_inch_of_rain_stays_below_no_travel(self) -> None:
        result = assess(Conditions(wind_mph=0, rain_in_hr=1.0, snow_in_hr=0), load_lb=0)

        assert result.level is SEVERE
        assert 3 <= result.index < 4

    def test_escalated_wind_keeps_its_gradient(self) -> None:
        light = assess(Conditions(wind_mph=36, rain_in_hr=0, snow_in_hr=0), load_lb=45_000)
        strong = assess(Conditions(wind_mph=44, rain_in_hr=0, snow_in_hr=0), load_lb=45_000)

        assert light.level is strong.level is SEVERE
        assert 3 <= light.index < strong.index < 4
