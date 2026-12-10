from pathlib import Path

import pytest
from django.test import Client


@pytest.fixture
def client() -> Client:
    return Client()


def test_health_returns_ok(client: Client) -> None:
    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_unknown_api_route_is_not_swallowed_by_the_spa(client: Client) -> None:
    response = client.get("/api/does-not-exist")

    assert response.status_code == 404


def test_spa_route_without_build_explains_how_to_run_dev_server(
    client: Client, settings, tmp_path: Path
) -> None:
    settings.FRONTEND_DIST_DIR = tmp_path

    response = client.get("/trips/123")

    assert response.status_code == 404
    assert b"npm run dev" in response.content


def test_spa_route_serves_built_index_without_caching(
    client: Client, settings, tmp_path: Path
) -> None:
    (tmp_path / "index.html").write_text("<!doctype html><div id='root'></div>")
    settings.FRONTEND_DIST_DIR = tmp_path

    response = client.get("/trips/123")

    assert response.status_code == 200
    assert response["Content-Type"] == "text/html"
    assert response["Cache-Control"] == "no-cache"
    assert b"id='root'" in b"".join(response.streaming_content)
