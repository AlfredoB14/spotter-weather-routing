from django.conf import settings
from django.http import FileResponse, HttpRequest, HttpResponse, HttpResponseNotFound


def spa_index(request: HttpRequest) -> HttpResponse:
    """Serve the built React app's index.html for any non-API route.

    In local development the frontend runs on Vite's dev server instead,
    so the build may not exist; answer with a clear 404 in that case.
    """
    index = settings.FRONTEND_DIST_DIR / "index.html"
    if not index.is_file():
        return HttpResponseNotFound(
            "Frontend build not found. In development, run the Vite dev server (npm run dev).",
            content_type="text/plain",
        )
    response = FileResponse(index.open("rb"), content_type="text/html")
    # index.html must always be revalidated so new deploys are picked up.
    response["Cache-Control"] = "no-cache"
    return response
