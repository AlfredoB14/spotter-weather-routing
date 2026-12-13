"""The synthetic winter storm used for demos (WEATHER_SCENARIO=winter_storm)."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.fakes import FakeRouter, straight_route
from trips.api import views
from trips.domain.risk import Conditions, RiskLevel, assess
from trips.planner import Place, TripRequest, plan_trip
from trips.providers.openmeteo import OpenMeteoClient
from trips.providers.scenario import (
    FRONT_SPEED_DEG_PER_H,
    SOURCE,
    Weather,
    WinterStormScenario,
    front_lon,
    storm_weather,
)

STORM_START = datetime(2026, 12, 13, 18, 0, tzinfo=UTC)


def level(weather: Weather, load_lb: float = 0) -> RiskLevel:
    conditions = Conditions(weather.wind_mph, weather.rain_in, weather.snow_in)
    return assess(conditions, load_lb).level


def at_front(lat: float, offset_deg: float = 0.0, hours: float = 0.0) -> Weather:
    return storm_weather(lat, front_lon(lat, hours) + offset_deg, hours)


class TestStormWeather:
    @pytest.mark.parametrize(
        ("lat", "lon"),
        [(47.0, -101.0), (29.0, -101.0), (40.0, -90.0), (33.0, -110.0)],
        ids=["north of it", "south of it", "ahead of it", "behind it"],
    )
    def test_calm_away_from_the_storm(self, lat: float, lon: float) -> None:
        assert level(storm_weather(lat, lon, 0.0), load_lb=80_000) is RiskLevel.LOW

    @pytest.mark.parametrize(
        ("offset_deg", "expected"),
        [(0.0, RiskLevel.SEVERE), (1.0, RiskLevel.HIGH), (2.0, RiskLevel.MODERATE)],
        ids=["core", "middle", "outer"],
    )
    @pytest.mark.parametrize("lat", [40.0, 33.0], ids=["snow", "rain"])
    def test_bands_step_down_away_from_the_front(
        self, lat: float, offset_deg: float, expected: RiskLevel
    ) -> None:
        assert level(at_front(lat, offset_deg)) is expected

    def test_snow_to_the_north_and_rain_to_the_south(self) -> None:
        north, south = at_front(40.0), at_front(33.0)
        assert (north.snow_in, north.rain_in) == (2.4, 0.0)
        assert (south.snow_in, south.rain_in) == (0.0, 0.7)

    def test_the_gale_applies_the_load_rule(self) -> None:
        gale = at_front(36.0, offset_deg=0.4)
        assert gale.wind_mph == 48.0
        assert level(gale, load_lb=30_000) is RiskLevel.SEVERE
        assert level(gale, load_lb=30_001) is RiskLevel.NO_TRAVEL

    def test_the_eye_is_no_travel_for_any_load(self) -> None:
        assert level(at_front(37.0), load_lb=0) is RiskLevel.NO_TRAVEL

    def test_the_front_moves_east_and_its_north_runs_ahead(self) -> None:
        assert front_lon(37.0, 10.0) - front_lon(37.0, 0.0) == pytest.approx(
            10 * FRONT_SPEED_DEG_PER_H
        )
        assert front_lon(42.0, 0.0) > front_lon(32.0, 0.0)
        assert level(storm_weather(37.0, -101.0, 0.0)) is RiskLevel.NO_TRAVEL
        assert level(storm_weather(37.0, -101.0, 10.0)) is RiskLevel.LOW


class TestProvider:
    def test_series_cover_the_requested_days_from_the_storm_start(self) -> None:
        provider = WinterStormScenario(clock=lambda: STORM_START.replace(minute=40))
        eye, outside = (37.0, -101.0), (47.0, -90.0)
        series = provider.hourly([eye, outside, eye], date(2026, 12, 13), date(2026, 12, 14))
        assert set(series) == {eye, outside}
        start_s = int(datetime(2026, 12, 13, tzinfo=UTC).timestamp())
        assert series[eye].start_s == start_s
        assert series[eye].hours == 48
        # The storm starts on the hour of the clock: 18:00, right over the eye.
        assert series[eye].wind_mph[18] == 57.0
        assert series[eye].wind_mph[0] == 9.0
        assert set(series[outside].wind_mph) == {9.0}

    def test_rejects_an_end_before_the_start(self) -> None:
        with pytest.raises(ValueError, match="end date"):
            WinterStormScenario().hourly([(37.0, -101.0)], date(2026, 12, 14), date(2026, 12, 13))

    def test_says_it_is_synthetic(self) -> None:
        provider = WinterStormScenario()
        assert (provider.source, provider.synthetic) == (SOURCE, True)


class TestWiring:
    def test_the_api_uses_the_storm_only_when_asked(self, settings) -> None:
        views.get_weather.cache_clear()
        try:
            settings.WEATHER_SCENARIO = "winter_storm"
            assert isinstance(views.get_weather(), WinterStormScenario)
            views.get_weather.cache_clear()
            settings.WEATHER_SCENARIO = ""
            assert isinstance(views.get_weather(), OpenMeteoClient)
        finally:
            views.get_weather.cache_clear()

    def test_a_plan_with_the_storm_is_marked_and_not_all_low(self) -> None:
        # Straight north along 97 W, leaving an hour after the storm starts 4 degrees west.
        route = straight_route([(35.0, -97.0), (40.0, -97.0)], "fastest", mph=60)
        trip = TripRequest(
            origin=Place(35.0, -97.0, "Origin"),
            destination=Place(40.0, -97.0, "Destination"),
            departure=STORM_START + timedelta(hours=1),
            load_lb=35_000,
            hos=True,
        )
        result = plan_trip(
            trip,
            router=FakeRouter([route]),
            weather=WinterStormScenario(clock=lambda: STORM_START),
            now=STORM_START,
        )
        assert result["weather"]["source"] == SOURCE
        assert result["weather"]["synthetic"] is True
        levels = {cp["level"] for cp in result["routes"][0]["checkpoints"]["10"]}
        assert levels - {"low"}
