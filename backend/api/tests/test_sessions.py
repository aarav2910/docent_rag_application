import uuid

import pytest

from api.routes import sessions
from api.tests.conftest import signed_in
from api.tests.fake_supabase import FakeSupabase

A, B = signed_in("user-a"), signed_in("user-b")


def add_document(project, session, owner="user-a"):
    row = project.add("documents", owner, session_id=session["id"])
    project.files.add(f"{owner}/{row['id']}")
    return row


def titles(response):
    return [item["title"] for item in response.json()["items"]]


def test_create_with_and_without_a_title(project, web):
    plain = web.post("/api/sessions", headers=A)
    named = web.post("/api/sessions", headers=A, json={"title": "  Taxes  "})

    assert (plain.status_code, named.status_code) == (201, 201)
    assert (plain.json()["title"], named.json()["title"]) == ("New session", "Taxes")
    assert set(named.json()) == {"id", "title", "created_at"}


def test_list_is_newest_first_and_paged(project, web):
    for title in ("one", "two", "three"):
        project.add("sessions", "user-a", title=title)
    project.add("sessions", "user-b", title="not yours")

    everything = web.get("/api/sessions", headers=A)
    page = web.get("/api/sessions?limit=1&offset=1", headers=A)
    past_the_end = web.get("/api/sessions?offset=10", headers=A)

    assert titles(everything) == ["three", "two", "one"]
    assert everything.json()["total"] == 3
    assert (titles(page), page.json()["total"]) == (["two"], 3)
    assert past_the_end.json() == {"items": [], "total": 3}


@pytest.mark.parametrize("query", ["limit=0", "limit=101", "offset=-1", "limit=x"])
def test_list_rejects_bad_paging(project, web, query):
    response = web.get(f"/api/sessions?{query}", headers=A)

    assert response.status_code == 400
    assert response.json()["error"]["code"] == "INVALID_REQUEST"


def test_rename(project, web):
    session = project.add("sessions", "user-a", title="old")

    response = web.patch(f"/api/sessions/{session['id']}", headers=A, json={"title": "new"})

    assert (response.status_code, response.json()["title"]) == (200, "new")


@pytest.mark.parametrize(
    "body", [{}, {"title": "   "}, {"title": "x" * 101}, {"title": "a\x00b"}, {"title": 5}]
)
def test_bad_titles_are_rejected(project, web, body):
    session = project.add("sessions", "user-a", title="old")

    response = web.patch(f"/api/sessions/{session['id']}", headers=A, json=body)

    assert response.status_code == 400
    assert session["title"] == "old"


def test_broken_json_and_a_bad_id_are_invalid_requests(project, web):
    broken = web.post(
        "/api/sessions", headers={**A, "Content-Type": "application/json"}, content="{oops"
    )
    bad_id = web.delete("/api/sessions/not-a-uuid", headers=A)

    assert broken.json()["error"]["message"] == "Invalid value for: body."
    assert bad_id.status_code == 400


@pytest.mark.parametrize("method", ["patch", "delete"])
def test_another_users_session_is_not_found(project, web, method):
    session = project.add("sessions", "user-a", title="private")
    add_document(project, session)
    body = {"json": {"title": "taken"}} if method == "patch" else {}

    theirs = web.request(method, f"/api/sessions/{session['id']}", headers=B, **body)
    missing = web.request(method, f"/api/sessions/{uuid.uuid4()}", headers=B, **body)

    assert theirs.status_code == missing.status_code == 404
    assert theirs.json() == missing.json()
    assert session["title"] == "private" and session in project.tables["sessions"]
    assert len(project.files) == 1 and project.calls == []


def test_delete_removes_every_file_before_the_row(project, web, monkeypatch):
    monkeypatch.setattr(sessions, "FILES_PER_REQUEST", 2)
    monkeypatch.setattr(sessions, "ROWS_PER_REQUEST", 2)
    session, other = (project.add("sessions", "user-a", title=t) for t in ("gone", "stays"))
    documents = [add_document(project, session) for _ in range(5)]
    kept = add_document(project, other)

    response = web.delete(f"/api/sessions/{session['id']}", headers=A)

    assert response.status_code == 204 and response.content == b""
    assert [kind for kind, _ in project.calls] == ["remove"] * 3 + ["delete"]
    removed = [path for kind, paths in project.calls if kind == "remove" for path in paths]
    assert sorted(removed) == sorted(f"user-a/{d['id']}" for d in documents)
    assert project.files == {f"user-a/{kept['id']}"}
    assert project.tables["sessions"] == [other]


def test_delete_without_documents(project, web):
    session = project.add("sessions", "user-a", title="empty")

    assert web.delete(f"/api/sessions/{session['id']}", headers=A).status_code == 204
    assert project.calls == [("delete", "sessions")]


def test_the_session_is_kept_if_its_files_cannot_be_removed(project, web):
    session = project.add("sessions", "user-a", title="keep")
    add_document(project, session)
    project.storage_error = RuntimeError("storage is down")

    response = web.delete(f"/api/sessions/{session['id']}", headers=A)

    assert response.status_code == 502
    assert response.json()["error"]["code"] == "STORAGE_ERROR"
    assert "storage is down" not in response.text
    assert project.tables["sessions"] == [session]
