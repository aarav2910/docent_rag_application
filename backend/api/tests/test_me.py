from api.tests.conftest import signed_in


def test_health_needs_no_token(api, clients):
    assert api.get("/health").json() == {"status": "ok"}
    assert clients == []


def test_me_shows_the_user_usage_and_limits(api, clients):
    response = api.get("/api/me", headers=signed_in())

    assert response.status_code == 200
    assert response.json() == {
        "id": "user-a",
        "email": "a@example.com",
        "usage": {"documents": 3, "questions_today": 0},
        "limits": {
            "documents": 30,
            "questions_per_minute": 5,
            "questions_per_day": 30,
            "uploads_per_minute": 20,
        },
    }
    clients[0].table.assert_called_once_with("documents")
    clients[0].table.return_value.select.assert_called_once_with("id", count="exact", head=True)


def test_counts_only_what_that_users_client_returns(api):
    assert api.get("/api/me", headers=signed_in("token-b")).json()["usage"]["documents"] == 0
