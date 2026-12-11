"""The planner end to end, with fake providers and synthetic weather."""

from datetime import UTC, date, datetime, timedelta

import pytest

from tests.fakes import FakeRouter, FakeWeather, calm, straight_route
from trips.domain import corridor
from trips.domain.checkpoints import INTERVALS_MI, checkpoints
from trips.planner import Place, TripRequest, plan_trip

DEPARTURE = datetime(2026, 12, 11, 14, 0, tzinfo=UTC)
NOW = DEPARTURE - timedelta(hours=1)
ORIGIN, DESTINATION = Place(35.0, -97.0, "Origin"), Place(40.0, -97.0, "Destination")

# Three ~350 mi routes north: A straight (fastest), B bends east, C bends west.
ROUTE_A = straight_route([(35.0, -97.0), (40.0, -97.0)], "fastest", mph=60)
ROUTE_B = straight_route([(35.0, -97.0), (37.5, -96.0), (40.0, -97.0)], "alternative", mph=60)
ROUTE_C = straight_route([(35.0, -97.0), (37.5, -98.5), (40.0, -97.0)], "eco", mph=60)


def snowstorm(lat: float, lon: float, moment: datetime) -> tuple:
    """2.5 in/hr of snow (Severe) between 37 and 38 N, east of 97.6 W."""
    if 37.0 <= lat <= 38.0 and lon > -97.6:
        return (10.0, 20.0, 0.0, 0.0, 2.5)
    return calm(lat, lon, moment)


def gale(lat: float, lon: float, moment: datetime) -> tuple:
    return (60.0, 75.0, 0.0, 0.0, 0.0)  # No Travel for any load


def plan(
    routes: tuple = (ROUTE_A, ROUTE_B, ROUTE_C),
    weather: FakeWeather | None = None,
    **trip: object,
) -> dict:
    request = TripRequest(
        **{
            "origin": ORIGIN,
            "destination": DESTINATION,
            "departure": DEPARTURE,
            "load_lb": 20_000,
            "hos": True,
            **trip,
        }
    )
    return plan_trip(request, router=FakeRouter(routes), weather=weather or FakeWeather(), now=NOW)


class TestShape:
    def test_routes_intervals_and_checkpoints(self) -> None:
        result = plan()
        assert [r["id"] for r in result["routes"]] == ["A", "B", "C"]
        assert [r["source"] for r in result["routes"]] == ["fastest", "alternative", "eco"]
        assert result["intervals"] == [10, 25, 50]
        assert result["default_interval"] == 25
        for route, domain in zip(result["routes"], (ROUTE_A, ROUTE_B, ROUTE_C), strict=True):
            for k in INTERVALS_MI:
                cps = route["checkpoints"][str(k)]
                assert len(cps) == len(checkpoints(domain.length_mi, k))
                assert sum(cp["covered_mi"] for cp in cps) == pytest.approx(
                    domain.length_mi, abs=0.01
                )
                etas = [cp["eta"] for cp in cps]
                assert etas == sorted(etas)

    def test_trip_echo_and_weight(self) -> None:
        trip = plan(load_lb=50_000)["trip"]
        assert trip["origin"] == {"lat": 35.0, "lon": -97.0, "label": "Origin"}
        assert trip["departure_at"] == "2026-12-11T14:00:00Z"
        assert trip["gross_weight_lb"] == 83_000
        assert trip["over_gross_limit"] is True

    def test_geometry_is_geojson_with_miles(self) -> None:
        route = plan()["routes"][0]
        coords = route["geometry"]["coordinates"]
        assert route["geometry"]["type"] == "LineString"
        assert coords[0] == [-97.0, 35.0]  # [lon, lat]
        assert coords[-1] == [-97.0, 40.0]
        assert len(route["geometry_miles"]) == len(coords)
        assert route["geometry_miles"][-1] == pytest.approx(route["length_mi"], abs=0.05)

    def test_timeline_runs_from_departure_to_arrival(self) -> None:
        route = plan()["routes"][0]
        assert route["timeline"][0] == [0, 0]
        assert route["timeline"][-1] == [route["total_time_s"], pytest.approx(ROUTE_A.length_mi)]
        assert route["arrival_at"] == (
            (DEPARTURE + timedelta(seconds=route["total_time_s"]))
            .isoformat()
            .replace("+00:00", "Z")
        )


class TestWeatherAtEta:
    def test_samples_each_checkpoint_at_its_eta(self) -> None:
        # Wind equals the hours elapsed since the series start (00:00 UTC).
        def clock(lat: float, lon: float, moment: datetime) -> tuple:
            return (moment.hour + moment.day * 24 - 11 * 24, 0.0, 0.0, 0.0, 0.0)

        route = plan(weather=FakeWeather(clock))["routes"][0]
        for cp in route["checkpoints"]["50"]:
            eta = datetime.fromisoformat(cp["eta"])
            expected = (eta - datetime(2026, 12, 11, tzinfo=UTC)).total_seconds() / 3600
            assert cp["wind_mph"] == pytest.approx(expected, abs=0.01)

    def test_fetches_the_days_covering_the_heatmap_and_arrivals(self) -> None:
        weather = FakeWeather()
        plan(weather=weather)
        ((locations, start, end),) = weather.calls
        assert start == date(2026, 12, 11)
        assert end == date(2026, 12, 13)  # departure + 48 h (+1 h) is Dec 13, 15:00
        assert len(locations) == len(set(locations))

    def test_storm_makes_the_detour_the_recommendation(self) -> None:
        result = plan(weather=FakeWeather(snowstorm))
        metrics = {r["id"]: r["metrics"]["25"] for r in result["routes"]}
        assert metrics["A"]["miles_by_level"]["severe"] > 0
        assert metrics["B"]["miles_by_level"]["severe"] > 0
        assert metrics["C"]["miles_by_level"]["severe"] == 0
        for k in ("10", "25", "50"):
            rec = result["recommendation"][k]
            assert rec["route_id"] == "C"
            assert rec["ranking"][0] == "C"
            assert rec["decided_by"] == "severe_miles"
        explanation = result["recommendation"]["25"]["explanation"]
        assert explanation[0].startswith("Fewest Severe miles: 0 vs ")
        assert "slower than the fastest route (Route A), but avoids" in explanation[1]
        severe = [cp for cp in result["routes"][0]["checkpoints"]["10"] if cp["level"] == "severe"]
        assert severe
        assert severe[0]["reasons"] == ["Snow 2.5 in/hr → Severe"]

    def test_calm_weather_picks_the_fastest(self) -> None:
        rec = plan()["recommendation"]["25"]
        assert rec["route_id"] == "A"
        assert rec["decided_by"] == "total_time"
        assert rec["explanation"][0].startswith("Same risk as Route ")

    def test_no_travel_everywhere_recommends_nothing(self) -> None:
        result = plan(weather=FakeWeather(gale))
        rec = result["recommendation"]["25"]
        assert rec["route_id"] is None
        assert rec["all_no_travel"] is True
        assert rec["best_available_id"] == "A"
        first = result["routes"][0]["metrics"]["25"]["first_no_travel"]
        assert first["mile"] == 0
        assert first["eta"] == "2026-12-11T14:00:00Z"
        assert first["reasons"] == ["Wind 60 mph → No Travel"]


class TestHos:
    SLOW = straight_route([(35.0, -97.0), (40.0, -97.0)], "fastest", mph=30)  # ~11.5 h

    def test_stops_are_placed_on_the_route_and_the_clock(self) -> None:
        route = plan(routes=(self.SLOW,))["routes"][0]
        stops = route["hos_stops"]
        assert [s["kind"] for s in stops] == ["break", "rest"]
        assert stops[0]["start_at"] == "2026-12-11T22:00:00Z"  # after 8 h of driving
        assert stops[0]["mile"] == pytest.approx(240, abs=0.01)
        assert stops[1]["end_s"] - stops[1]["start_s"] == 10 * 3600
        assert route["total_time_s"] == route["drive_time_s"] + 10.5 * 3600

    def test_switch_off_means_no_stops(self) -> None:
        route = plan(routes=(self.SLOW,), hos=False)["routes"][0]
        assert route["hos_stops"] == []
        assert route["total_time_s"] == route["drive_time_s"]


class TestHeatmap:
    def test_one_value_per_hour_for_each_node(self) -> None:
        heatmap = plan()["heatmap"]
        assert heatmap["start_at"] == "2026-12-11T14:00:00Z"
        assert heatmap["hours"] == 48
        assert heatmap["cell_deg"] == 0.3
        features = heatmap["points"]["features"]
        assert features
        assert set(features[0]["properties"]) == {f"h{h}" for h in range(49)}
        assert features[0]["geometry"]["type"] == "Point"

    def test_follows_the_storm_in_time(self) -> None:
        def evening_storm(lat: float, lon: float, moment: datetime) -> tuple:
            if 18 <= moment.hour < 22 and moment.day == 11:  # 4 h to 8 h after departure
                return (10.0, 20.0, 0.0, 0.0, 2.5)
            return calm(lat, lon, moment)

        features = plan(weather=FakeWeather(evening_storm))["heatmap"]["points"]["features"]
        props = features[0]["properties"]
        assert props["h0"] < 1
        assert 3 <= props["h5"] < 4  # 19:00: inside the storm, Severe band
        assert props["h12"] < 1


class TestNotes:
    def test_fewer_routes_and_heavy_load(self) -> None:
        notes = plan(routes=(ROUTE_A,), load_lb=60_000)["notes"]
        assert "Only 1 distinct route found for this trip." in notes
        assert any("above the 80,000 lb federal limit" in n for n in notes)

    def test_missing_forecast_values_are_flagged(self) -> None:
        def gappy(lat: float, lon: float, moment: datetime) -> tuple:
            return (None, None, None, None, None)

        result = plan(weather=FakeWeather(gappy))
        assert result["routes"][0]["checkpoints"]["50"][0]["weather_complete"] is False
        assert any("missing" in n for n in result["notes"])

    def test_coarser_checkpoint_grid_is_noted(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr(corridor, "CHECKPOINT_BUDGET", 10)
        result = plan()
        assert result["weather"]["checkpoint_cell_deg"] > 0.1
        assert any(n.startswith("Long trip: checkpoint weather uses a") for n in result["notes"])

    def test_no_notes_for_a_normal_trip(self) -> None:
        assert plan()["notes"] == []
