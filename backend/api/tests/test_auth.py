import re

import pytest
from fastapi.routing import APIRoute
from supabase_auth.errors import AuthApiError

from api import auth
from api.config import Settings
from api.main import app
from api.tests.conftest import signed_in

NOT_SIGNED_IN = {"error": {"code": "NOT_SIGNED_IN", "message": "Please sign in."}}


def api_endpoints():
    """Read from the app's own description, so new endpoints are covered too."""
    for path, operations in app.openapi()["paths"].items():
        if path.startswith("/api"):
            for method in operations:
                yield method.upper(), re.sub(r"{\w+}", "00000000-0000-0000-0000-000000000000", path)


@pytest.mark.parametrize("method,path", list(api_endpoints()))
def test_every_api_endpoint_needs_a_token(api, method, path):
    response = api.request(method, path)

    assert response.status_code == 401
    assert response.json() == NOT_SIGNED_IN


@pytest.mark.parametrize("header", ["Bearer wrong", "Basic abc", "Bearer", "Bearer caf\u00e9"])
def test_a_bad_token_is_rejected(api, header):
    response = api.get("/api/me", headers={"Authorization": header.encode("latin-1")})

    assert response.status_code == 401
    assert response.json() == NOT_SIGNED_IN


def test_supabase_trouble_is_not_reported_as_signed_out(api, monkeypatch, clients):
    create = auth.create_client

    def broken(*args, **kwargs):
        client = create(*args, **kwargs)
        client.auth.get_user.side_effect = AuthApiError("boom", 500, None)
        return client

    monkeypatch.setattr(auth, "create_client", broken)

    response = api.get("/api/me", headers=signed_in())

    assert response.status_code == 500
    assert response.json()["error"]["code"] == "INTERNAL_ERROR"


def test_each_request_gets_its_own_client(api, clients):
    for token in ("token-a", "token-b", "token-a"):
        api.get("/api/me", headers=signed_in(token))

    assert [client.token for client in clients] == ["token-a", "token-b", "token-a"]
    assert len({id(client) for client in clients}) == 3
    for client in clients:
        client.auth.get_user.assert_called_once_with(client.token)
        assert not client.options.persist_session
        assert not client.options.auto_refresh_token


def test_the_real_client_sends_the_users_token_to_database_and_storage():
    settings = Settings(
        supabase_url="https://test.supabase.co", supabase_publishable_key="sb_publishable_test"
    )

    client = auth.create_user_client(settings, "users-token")

    for sent in (client.postgrest.headers, client.storage._headers):
        headers = {name.lower(): value for name, value in sent.items()}
        assert headers["authorization"] == "Bearer users-token"
        assert headers["apikey"] == "sb_publishable_test"


def test_a_secret_key_is_refused_without_being_printed():
    with pytest.raises(ValueError) as error:
        Settings(supabase_url="https://x.co", supabase_publishable_key="sb_secret_abc123")

    assert "abc123" not in str(error.value)
