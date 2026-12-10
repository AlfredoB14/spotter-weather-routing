import math

import pytest

from trips.domain.risk import RAIN_IN_HR, SNOW_IN_HR, WIND_MPH, RiskLevel, wind_risk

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
