"""The streaming chat endpoint."""

import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from rag import answer, llm
from api.tests.conftest import signed_in
from api.tests.test_rag import chunk, rate_limited

A, B = signed_in("user-a"), signed_in("user-b")


def piece(text):
    return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=text))])


@pytest.fixture
def model(monkeypatch):
    """The LLM streams `pieces`. An exception among them is raised in its place."""
    fake = SimpleNamespace(pieces=["Ten ", "days [1]", " [9]."], calls=[])

    def create(**options):
        fake.calls.append(options)

        def stream():
            yield SimpleNamespace(choices=[])
            for item in fake.pieces:
                if isinstance(item, Exception):
                    raise item
                yield piece(item)

        return stream()

    client = MagicMock()
    client.chat.completions.create.side_effect = create
    monkeypatch.setattr(llm.openai, "OpenAI", lambda **options: client)
    monkeypatch.setattr(answer, "embed_question", lambda text, key: [0.0] * 384)
    return fake


@pytest.fixture
def session(project):
    row = project.add("sessions", "user-a", title="s")
    project.matches[row["id"]] = [chunk(1)]
    return row


def ask(web, session, headers=A, **body):
    url = f"/api/sessions/{session['id']}/chat/stream"
    return web.post(url, headers=headers, json={"question": "Days?", **body})


def events(response):
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/x-ndjson")
    return [json.loads(text) for text in response.text.splitlines()]


def test_pieces_then_the_cleaned_and_saved_answer(project, web, session, model):
    *deltas, done = events(ask(web, session))

    assert deltas == [{"type": "delta", "text": text} for text in model.pieces]
    message = done["message"]
    assert done["type"] == "done" and message["answer"] == "Ten days [1]."
    assert [source["number"] for source in message["sources"]] == [1]
    saved = project.tables["messages"]
    assert [(row["id"], row["answer"]) for row in saved] == [(message["id"], "Ten days [1].")]
    assert model.calls[0]["stream"] is True


@pytest.mark.parametrize(
    "failure,code",
    [(rate_limited(), "AI_BUSY"), (RuntimeError("private prompt"), "AI_ERROR")],
)
def test_a_stream_that_fails_ends_in_an_error_and_saves_nothing(
    project, web, session, model, caplog, failure, code
):
    model.pieces = ["Ten ", failure]

    response = ask(web, session)

    first, last = events(response)
    assert first["type"] == "delta"
    assert (last["type"], last["code"]) == ("error", code) and last["message"]
    assert project.tables["messages"] == []
    assert "private prompt" not in response.text + caplog.text


@pytest.mark.parametrize("pieces", [[], ["", None], ["  \n"]])
def test_an_empty_stream_is_an_error(project, web, session, model, pieces):
    model.pieces = pieces

    assert events(ask(web, session))[-1]["code"] == "AI_ERROR"
    assert project.tables["messages"] == []


def test_a_rejected_own_key(project, web, session, model):
    model.pieces = [RuntimeError("sk-private-key")]
    own = {"provider": "openai", "name": "m", "api_key": "sk-private-key"}

    response = ask(web, session, model=own)

    assert events(response)[-1]["code"] == "MODEL_ERROR"
    assert "sk-private-key" not in response.text


def test_nothing_found(project, web, session, model):
    project.matches[session["id"]] = []

    (done,) = events(ask(web, session))

    assert done["message"]["answer"] == answer.NOTHING_FOUND
    assert model.calls == [] and len(project.tables["messages"]) == 1


def test_errors_before_the_stream_are_ordinary_ones(project, web, session, model):
    other = ask(web, session, headers=B)
    for _ in range(5):
        ask(web, session)
    limited = ask(web, session)

    assert (other.status_code, other.json()["error"]["code"]) == (404, "NOT_FOUND")
    assert (limited.status_code, limited.json()["error"]["code"]) == (429, "RATE_LIMITED")
