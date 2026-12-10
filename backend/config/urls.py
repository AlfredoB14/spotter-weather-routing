from django.urls import include, path, re_path

from .views import spa_index

urlpatterns = [
    path("api/", include("trips.api.urls")),
    # Any other path is a client-side route of the React app.
    re_path(r"^(?!api/|static/).*$", spa_index, name="spa"),
]
