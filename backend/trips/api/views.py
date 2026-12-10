from rest_framework.decorators import api_view
from rest_framework.request import Request
from rest_framework.response import Response


@api_view(["GET"])
def health(request: Request) -> Response:
    """Liveness probe used by Railway and the frontend status chip."""
    return Response({"status": "ok"})
