import logging

import httpx
import pytest
import respx


def test_http_client_logs_stay_below_info() -> None:
    assert logging.getLogger("httpx").getEffectiveLevel() >= logging.WARNING
    assert logging.getLogger("httpcore").getEffectiveLevel() >= logging.WARNING


@respx.mock
def test_request_urls_with_keys_are_not_logged(caplog: pytest.LogCaptureFixture) -> None:
    respx.get("https://api.example.com/route").respond(json={})
    with caplog.at_level(logging.INFO):
        httpx.get("https://api.example.com/route", params={"key": "secret-value"})
    assert "secret-value" not in caplog.text
