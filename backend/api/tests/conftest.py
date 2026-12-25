"""Fake Supabase for the tests. No request leaves the computer."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock

# Set before the app is imported. These win over anything in api/.env.
os.environ["SUPABASE_URL"] = "https://test.supabase.co"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test"
os.environ["ALLOWED_ORIGIN"] = "http://localhost:5173"
os.environ["LLM_API_KEY"] = "test-llm-key"
os.environ["OPENAI_API_KEY"] = "test-openai-key"

import pytest
from fastapi.testclient import TestClient
from supabase_auth.errors import AuthApiError

from api import auth
from api import limits
from api.main import app
from api.tests.fake_supabase import FakeSupabase
from rag import llm

USERS = {"token-a": ("user-a", "a@example.com", 3), "token-b": ("user-b", "b@example.com", 0)}


@pytest.fixture(autouse=True)
def fresh_limits():
    limits.reset()


@pytest.fixture(autouse=True)
def no_llm(monkeypatch):
    """A test that does not fake the LLM or the embeddings must not reach the real ones."""
    refuse = MagicMock(side_effect=RuntimeError("no OpenAI client in tests"))
    monkeypatch.setattr(llm.openai, "OpenAI", refuse)


@pytest.fixture
def clients(monkeypatch):
    """Replaces create_client. Holds every client made, in order."""
    made = []

    def create_client(url, key, options):
        token = options.headers["Authorization"].removeprefix("Bearer ")
        client = MagicMock(token=token, key=key, options=options)

        def get_user(value):
            if value not in USERS:
                raise AuthApiError("invalid JWT", 403, "bad_jwt")
            user_id, email, _ = USERS[value]
            return SimpleNamespace(user=SimpleNamespace(id=user_id, email=email))

        client.auth.get_user.side_effect = get_user
        select = client.table.return_value.select.return_value
        select.execute.return_value = SimpleNamespace(count=USERS.get(token, (0, 0, 0))[2])
        made.append(client)
        return client

    monkeypatch.setattr(auth, "create_client", create_client)
    return made


@pytest.fixture
def api(clients):
    return TestClient(app)


def signed_in(token="token-a"):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def project(monkeypatch):
    """A fake with real rows and files. The token is simply the user's id."""
    fake = FakeSupabase()

    def create_client(url, key, options):
        return fake.client_for(options.headers["Authorization"].removeprefix("Bearer "))

    monkeypatch.setattr(auth, "create_client", create_client)
    return fake


@pytest.fixture
def web():
    return TestClient(app)
