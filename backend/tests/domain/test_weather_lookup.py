from datetime import UTC, datetime, timedelta, timezone

import pytest

from trips.domain.weather_lookup import HourlySeries, WeatherSample, sample_at

T0 = datetime(2026, 12, 11, 12, 0, tzinfo=UTC)


def series(**overrides: tuple) -> HourlySeries:
    """Three hours starting at T0 (12:00, 13:00, 14:00 UTC)."""
    values = {
        "wind_mph": (10.0, 30.0, 20.0),
        "gust_mph": (15.0, 45.0, 25.0),
        "rain_in": (0.0, 0.3, 0.05),
        "snow_in": (0.0, 0.0, 1.2),
        **overrides,
    }
    return HourlySeries(start_s=int(T0.timestamp()), **values)


class TestSampleAt:
    def test_on_the_hour(self) -> None:
        # 13:00 exactly: wind at 13:00, precipitation of the hour ending 13:00.
        assert sample_at(series(), T0 + timedelta(hours=1)) == WeatherSample(30.0, 45.0, 0.3, 0.0)

    def test_between_hours_wind_interpolates_and_totals_use_the_next_hour(self) -> None:
        sample = sample_at(series(), T0 + timedelta(hours=1, minutes=15))
        assert sample.wind_mph == pytest.approx(27.5)  # 30 -> 20, a quarter of the way
        assert sample.gust_mph == 25.0  # max of 13:00-14:00
        assert sample.rain_in_hr == 0.05  # total of 13:00-14:00
        assert sample.snow_in_hr == 1.2

    def test_just_after_an_hour_uses_the_following_hour_totals(self) -> None:
        sample = sample_at(series(), T0 + timedelta(seconds=1))
        assert sample.rain_in_hr == 0.3
        assert sample.wind_mph == pytest.approx(10.0, abs=0.01)

    def test_clamps_outside_the_series(self) -> None:
        assert sample_at(series(), T0 - timedelta(hours=3)).wind_mph == 10.0
        assert sample_at(series(), T0 + timedelta(days=2)).snow_in_hr == 1.2

    def test_any_time_zone_maps_to_the_same_instant(self) -> None:
        central = datetime(2026, 12, 11, 7, 0, tzinfo=timezone(timedelta(hours=-6)))  # 13:00 UTC
        assert sample_at(series(), central).wind_mph == 30.0

    def test_missing_values_count_as_zero_and_are_flagged(self) -> None:
        sample = sample_at(series(rain_in=(0.0, None, 0.05)), T0 + timedelta(minutes=30))
        assert sample.rain_in_hr == 0.0
        assert not sample.complete

    def test_missing_wind_uses_the_other_neighbour(self) -> None:
        sample = sample_at(series(wind_mph=(10.0, None, 20.0)), T0 + timedelta(minutes=30))
        assert sample.wind_mph == 10.0
        assert not sample.complete


class TestSeries:
    def test_from_open_meteo_adds_showers_to_rain(self) -> None:
        hourly = {
            "time": [int(T0.timestamp()), int(T0.timestamp()) + 3600],
            "wind_speed_10m": [12.3, None],
            "wind_gusts_10m": [20.1, 22.0],
            "rain": [0.1, None],
            "showers": [0.2, None],
            "snowfall": [0.0, 0.4],
        }
        parsed = HourlySeries.from_open_meteo(hourly)
        assert parsed.start_s == int(T0.timestamp())
        assert parsed.rain_in == (0.3, None)  # 0.1 + 0.2 without float noise
        assert parsed.wind_mph == (12.3, None)
        assert parsed.snow_in == (0.0, 0.4)
        assert parsed.hours == 2

    def test_rain_or_showers_alone_still_counts(self) -> None:
        hourly = {
            "time": [int(T0.timestamp())],
            "wind_speed_10m": [0.0],
            "wind_gusts_10m": [0.0],
            "rain": [None],
            "showers": [0.25],
            "snowfall": [0.0],
        }
        assert HourlySeries.from_open_meteo(hourly).rain_in == (0.25,)

    @pytest.mark.parametrize(
        ("kwargs", "message"),
        [
            ({"wind_mph": (), "gust_mph": (), "rain_in": (), "snow_in": ()}, "at least one"),
            ({"gust_mph": (1.0,)}, "one value per hour"),
        ],
    )
    def test_rejects_invalid_series(self, kwargs: dict, message: str) -> None:
        with pytest.raises(ValueError, match=message):
            series(**kwargs)

    def test_must_start_on_the_hour(self) -> None:
        with pytest.raises(ValueError, match="on the hour"):
            HourlySeries(
                start_s=int(T0.timestamp()) + 60,
                wind_mph=(1.0,),
                gust_mph=(1.0,),
                rain_in=(0.0,),
                snow_in=(0.0,),
            )
