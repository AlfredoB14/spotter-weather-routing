"""Validation for the trip planning request."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from django.utils import timezone
from rest_framework import serializers

from trips.domain.geometry import haversine_mi

MAX_LOAD_LB = 80_000
EARLIEST_DEPARTURE = timedelta(hours=1)  # a trip that just started
LATEST_DEPARTURE = timedelta(days=7)  # keeps the whole trip inside the forecast range
MIN_TRIP_MI = 0.5


class PlaceSerializer(serializers.Serializer):
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)
    label = serializers.CharField(required=False, allow_blank=True, max_length=200, default="")


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure_at = serializers.DateTimeField()
    load_lb = serializers.FloatField(min_value=0, max_value=MAX_LOAD_LB)
    hos = serializers.BooleanField(default=True)

    def validate_departure_at(self, value: Any) -> Any:
        now = timezone.now()
        if value < now - EARLIEST_DEPARTURE:
            raise serializers.ValidationError("Departure can be at most 1 hour in the past.")
        if value > now + LATEST_DEPARTURE:
            raise serializers.ValidationError("Departure must be within the next 7 days.")
        return value

    def validate(self, attrs: dict[str, Any]) -> dict[str, Any]:
        origin, destination = attrs["origin"], attrs["destination"]
        distance = haversine_mi(
            (origin["lat"], origin["lon"]), (destination["lat"], destination["lon"])
        )
        if distance < MIN_TRIP_MI:
            raise serializers.ValidationError(
                {"destination": "Origin and destination must be different places."}
            )
        return attrs
