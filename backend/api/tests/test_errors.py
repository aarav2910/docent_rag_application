import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from api.main import app
from api.tests.conftest import signed_in

ORIGIN = "http://localhost:5173"


@pytest.fixture
def extra_routes():
    """Temporary routes, to reach errors that step 1 has no endpoint for."""
    before = list(app.router.routes)

    @app.get("/test/number")
    def number(value: int):
        return value

    @app.get("/test/crash")
    def crash():
        raise RuntimeError(" ".join(["private", "detail"]))

    yield
    app.router.routes[:] = before


def check_shape(response, status, code):
    assert response.status_code == status
    assert set(response.json()) == {"error"}
    assert set(response.json()["error"]) == {"code", "message"}
    assert response.json()["error"]["code"] == code


def test_validation_errors(api, extra_routes):
    response = api.get("/test/number?value=private")

    check_shape(response, 400, "INVALID_REQUEST")
    assert "private" not in response.text


def test_unknown_path_and_wrong_method(api):
    check_shape(api.get("/nope"), 404, "NOT_FOUND")
    check_shape(api.post("/health"), 405, "INVALID_REQUEST")


def test_a_crash_gives_no_details_and_keeps_cors_headers(api, extra_routes, caplog):
    response = api.get("/test/crash", headers={"Origin": ORIGIN})

    check_shape(response, 500, "INTERNAL_ERROR")
    assert "private detail" not in response.text + caplog.text
    assert "RuntimeError" in caplog.text
    assert response.headers["access-control-allow-origin"] == ORIGIN


def test_only_the_website_is_allowed_by_cors(api):
    def preflight(origin):
        return api.options(
            "/api/me",
            headers={"Origin": origin, "Access-Control-Request-Method": "GET"},
        )

    assert preflight(ORIGIN).headers["access-control-allow-origin"] == ORIGIN
    assert "access-control-allow-origin" not in preflight("https://evil.example").headers


def test_the_log_has_the_request_but_no_token_or_query(api, caplog):
    with caplog.at_level(logging.INFO, logger="api"):
        response = api.get("/api/me?q=private", headers=signed_in())

    assert "GET /api/me 200" in caplog.text
    assert response.headers["x-request-id"] in caplog.text
    assert "token-a" not in caplog.text
    assert "private" not in "".join(r.getMessage() for r in caplog.records if r.name == "api")
