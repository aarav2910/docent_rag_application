import threading
import time
from concurrent.futures import ThreadPoolExecutor

import pytest

from api import limits
from rag import answer
from api.tests.conftest import signed_in
from api.tests.fake_supabase import Bucket

A, B = signed_in("user-a"), signed_in("user-b")


@pytest.fixture
def clock(monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(limits.time, "monotonic", lambda: now[0])
    return now


@pytest.fixture(autouse=True)
def no_models(monkeypatch):
    monkeypatch.setattr(answer, "embed_question", lambda text, key: [0.0] * 384)


def session_for(project, user="user-a"):
    return project.add("sessions", user, title="s")["id"]


def ask(web, session, headers=A, question="Days?"):
    return web.post(f"/api/sessions/{session}/chat", headers=headers, json={"question": question})


def upload(web, session, headers=A, name="a.txt"):
    url = f"/api/sessions/{session}/documents"
    return web.post(url, headers=headers, files={"file": (name, b"text")})


def check_limited(response, words):
    assert response.status_code == 429
    assert response.json()["error"]["code"] == "RATE_LIMITED"
    assert words in response.json()["error"]["message"]


def questions_today(web, headers=A):
    return web.get("/api/me", headers=headers).json()["usage"]["questions_today"]


def test_5_questions_a_minute(project, web, clock):
    mine, theirs = session_for(project), session_for(project, "user-b")

    assert [ask(web, mine).status_code for _ in range(5)] == [200] * 5
    check_limited(ask(web, mine), "wait a minute")
    assert len(project.tables["messages"]) == 5
    assert ask(web, theirs, headers=B).status_code == 200

    clock[0] += 60
    assert ask(web, mine).status_code == 200


def test_30_questions_in_24_hours(project, web, clock):
    session = session_for(project)
    for _ in range(30):
        assert ask(web, session).status_code == 200
        clock[0] += 61

    check_limited(ask(web, session), "today")
    assert questions_today(web) == 30
    assert questions_today(web, B) == 0

    clock[0] += 24 * 60 * 60
    assert questions_today(web) == 0
    assert ask(web, session).status_code == 200


def test_refused_requests_do_not_count(project, web):
    mine = session_for(project)

    ask(web, mine, question="")  # invalid
    ask(web, mine, headers=B)  # not their session
    for _ in range(8):
        ask(web, mine)

    assert questions_today(web) == 5
    assert questions_today(web, B) == 0


def test_20_uploads_a_minute(project, web, clock):
    session = session_for(project)

    assert [upload(web, session).status_code for _ in range(20)] == [202] * 20
    check_limited(upload(web, session), "uploads")
    assert len(project.files) == 20

    clock[0] += 60
    assert upload(web, session).status_code == 202


def test_uploads_sent_together_cannot_pass_the_document_limit(project, web, monkeypatch):
    session = session_for(project)
    for _ in range(29):
        project.add("documents", "user-a", session_id=session)
    store = Bucket.upload

    def slow_upload(*args):
        time.sleep(0.05)  # long enough for the others to count the documents
        store(*args)

    monkeypatch.setattr(Bucket, "upload", slow_upload)
    together = threading.Barrier(3)

    def send(_):
        together.wait()
        return upload(web, session).status_code

    with ThreadPoolExecutor(3) as pool:
        statuses = sorted(pool.map(send, range(3)))

    assert statuses == [202, 429, 429]
    assert len(project.tables["documents"]) == 30
