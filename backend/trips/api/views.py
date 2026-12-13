from dataclasses import asdict
from functools import cache

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response

from trips.api.serializers import PlanRequestSerializer
from trips.planner import Place, TripRequest, plan_trip
from trips.providers.errors import ProviderError, ProviderUnavailable
from trips.providers.openmeteo import OpenMeteoClient
from trips.providers.tomtom import TomTomRouter, TomTomSearch

GEOCODE_MIN_CHARS = 3
GEOCODE_MAX_CHARS = 100


@api_view(["GET"])
def health(request: Request) -> Response:
    """Liveness probe used by Railway and the frontend status chip."""
    return Response({"status": "ok"})


# One shared client per process, so connections are reused across requests.
@cache
def get_router() -> TomTomRouter:
    return TomTomRouter(settings.TOMTOM_API_KEY)


@cache
def get_search() -> TomTomSearch:
    return TomTomSearch(settings.TOMTOM_API_KEY)


@cache
def get_weather() -> OpenMeteoClient:
    return OpenMeteoClient()


def provider_error_response(exc: ProviderError) -> Response:
    headers = {"Retry-After": "60"} if isinstance(exc, ProviderUnavailable) else None
    body = {"detail": f"{exc.message[:1].upper()}{exc.message[1:]}.", "source": exc.provider}
    return Response(body, status=exc.status_code, headers=headers)


@api_view(["GET"])
def geocode(request: Request) -> Response:
    """US places matching ``q``, for the origin and destination fields."""
    query = " ".join(request.query_params.get("q", "").split())
    if not GEOCODE_MIN_CHARS <= len(query) <= GEOCODE_MAX_CHARS:
        message = f"Type {GEOCODE_MIN_CHARS} to {GEOCODE_MAX_CHARS} characters."
        return Response({"q": [message]}, status=status.HTTP_400_BAD_REQUEST)
    try:
        matches = get_search().search(query)
    except ProviderError as exc:
        return provider_error_response(exc)
    return Response({"results": [asdict(m) for m in matches]})


@api_view(["POST"])
def plan(request: Request) -> Response:
    """Plan a trip: three routes with weather risk along each, and a recommendation."""
    serializer = PlanRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    trip = TripRequest(
        origin=Place(**data["origin"]),
        destination=Place(**data["destination"]),
        departure=data["departure_at"],
        load_lb=data["load_lb"],
        hos=data["hos"],
    )
    try:
        payload = plan_trip(trip, router=get_router(), weather=get_weather())
    except ProviderError as exc:
        return provider_error_response(exc)
    return Response(payload)
