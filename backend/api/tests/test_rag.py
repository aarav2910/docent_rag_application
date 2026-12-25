import uuid
from types import SimpleNamespace
from unittest.mock import MagicMock

import httpx
import openai
import pytest

from rag import answer, embedding, llm, memory
from rag.prompt import REWRITE_PROMPT, SYSTEM_PROMPT, build_messages, cite
from api import limits
from api.tests.conftest import signed_in

A, B = signed_in("user-a"), signed_in("user-b")


def chunk(n=1, **changes):
    return {
        "chunk_id": n, "document_id": str(uuid.UUID(int=n)), "file_name": "handbook.pdf",
        "text": f"Chunk {n} text.", "heading_path": ["Leave policy"], "page_start": 12,
        "page_end": 12, "score": 0.8, **changes,
    }


@pytest.fixture
def model(monkeypatch):
    """Records what was embedded and what the LLM was sent. `rewrite` is the reply
    to a rewrite call, or an error."""
    fake = SimpleNamespace(
        embedded=[], sent=[], rewrites=[], answer="Ten days [1].", rewrite="Rewritten?"
    )

    def embed(text, key):
        assert key.get_secret_value() == "test-openai-key"
        fake.embedded.append(text)
        return [0.0] * 384

    def ask(settings, messages, timeout=None):
        if messages[0]["content"] != REWRITE_PROMPT:
            fake.sent.append(messages)
            return fake.answer
        fake.rewrites.append((messages[-1]["content"], timeout))
        if isinstance(fake.rewrite, Exception):
            raise fake.rewrite
        return fake.rewrite

    monkeypatch.setattr(answer, "embed_question", embed)
    monkeypatch.setattr(answer, "ask_llm", ask)
    monkeypatch.setattr(memory, "ask_llm", ask)
    return fake


@pytest.fixture
def session(project):
    row = project.add("sessions", "user-a", title="s")
    project.matches[row["id"]] = [chunk(1), chunk(2)]
    return row


def ask(web, session, question, headers=A):
    url = f"/api/sessions/{session['id']}/chat"
    return web.post(url, headers=headers, json={"question": question})


def remember(project, session, number):
    project.add(
        "messages", "user-a", session_id=session["id"], question=f"Q{number}",
        answer=f"A{number} [1].", sources=[],
    )


def test_answer_is_returned_with_its_source_and_saved(project, web, session, model):
    response = ask(web, session, "  How many sick days?  ")

    body = response.json()
    assert response.status_code == 200
    assert body["answer"] == "Ten days [1]." and body["question"] == "How many sick days?"
    assert body["sources"] == [
        {
            "number": 1, "document_id": str(uuid.UUID(int=1)), "file_name": "handbook.pdf",
            "heading": "Leave policy", "page_start": 12, "page_end": 12, "text": "Chunk 1 text.",
        }
    ]
    assert project.tables["messages"][0]["id"] == body["id"]
    assert project.searches[0]["p_match_count"] == 30


def test_only_the_first_5_rows_reach_the_llm(project, web, session, model):
    project.matches[session["id"]] = [chunk(n) for n in range(1, 8)]
    model.answer = "Yes [5][6]."

    body = ask(web, session, "Code X-42?").json()

    sent = model.sent[0][-1]["content"]
    assert "Chunk 5 text." in sent and "Chunk 6 text." not in sent
    assert [source["number"] for source in body["sources"]] == [5]
    # The words are searched as typed; only the embedding gets the prefix
    assert project.searches[0]["p_query_text"] == "Code X-42?"


def test_only_the_last_5_exchanges_of_this_session_oldest_first(project, web, session, model):
    other = project.add("sessions", "user-a", title="other")
    for number in range(1, 8):
        remember(project, session, number)
    remember(project, other, 99)

    ask(web, session, "Next?")

    messages = model.sent[0]
    assert messages[0] == {"role": "system", "content": SYSTEM_PROMPT}
    assert [m["content"] for m in messages[1:-1:2]] == ["Q3", "Q4", "Q5", "Q6", "Q7"]
    assert messages[2] == {"role": "assistant", "content": "A3."}
    assert len(messages) == 12


def test_a_follow_up_is_rewritten_for_the_search_only(project, web, session, model):
    model.rewrite = "How many sick days do interns get?"

    ask(web, session, "Explain sick leave")
    response = ask(web, session, "What about interns?")

    assert model.rewrites == [
        ("Earlier questions:\n- Explain sick leave\n\nNew question: What about interns?", 10)
    ]
    assert model.embedded == ["Explain sick leave", model.rewrite]
    assert [search["p_query_text"] for search in project.searches] == model.embedded
    # The answer and the history keep the user's own words
    assert model.sent[1][-1]["content"].endswith("Question: What about interns?")
    assert response.json()["question"] == "What about interns?"
    assert project.tables["messages"][1]["question"] == "What about interns?"
    assert limits.questions.total("user-a") == 2


@pytest.mark.parametrize(
    "outcome",
    [lambda: rate_limited(), lambda: RuntimeError("private prompt"), lambda: reply(""), lambda: reply(None)],
)
def test_a_failed_rewrite_searches_with_the_previous_question(
    project, web, session, monkeypatch, outcome
):
    remember(project, session, 1)
    client, embedded = MagicMock(), []
    outcome = outcome()
    client.chat.completions.create.side_effect = [outcome, reply("Ten [1].")]
    monkeypatch.setattr(llm.openai, "OpenAI", lambda **options: client)
    monkeypatch.setattr(answer, "embed_question", lambda text, key: embedded.append(text) or [0.0] * 384)

    response = ask(web, session, "What about interns?")

    assert response.status_code == 200 and response.json()["answer"] == "Ten [1]."
    assert embedded == ["Q1 What about interns?"]


def test_with_no_chunks_the_llm_is_not_called(project, web, session, model):
    project.matches[session["id"]] = []

    response = ask(web, session, "Anything?")

    assert response.json()["answer"] == answer.NOTHING_FOUND
    assert response.json()["sources"] == [] and model.sent == []


def test_citations_that_match_no_source_are_removed(project, web, session, model):
    project.matches[session["id"]] = [chunk(1)]
    model.answer = "Ten days [1]. Also twelve [9]."

    body = ask(web, session, "Days?").json()

    assert body["answer"] == "Ten days [1]. Also twelve."
    assert [source["number"] for source in body["sources"]] == [1]


@pytest.mark.parametrize(
    "answer,expected,numbers",
    [
        ("Yes [2].", "Yes [2].", [2]),
        ("Yes [1, 2, 7].", "Yes [1][2].", [1, 2]),
        ("Yes 【2†L1-L3】.", "Yes [2].", [2]),
        ("No sources here.", "No sources here.", []),
    ],
)
def test_citation_forms(answer, expected, numbers):
    text, sources = cite(answer, [chunk(1), chunk(2)])

    assert (text, [s["number"] for s in sources]) == (expected, numbers)


def test_empty_heading_and_pages_are_left_out():
    plain = chunk(1, heading_path=None, page_start=None, page_end=None)

    content = build_messages([], [plain, chunk(2, page_end=13)], "Q?")[-1]["content"]

    assert "[1] handbook.pdf\nChunk 1 text." in content
    assert "[2] handbook.pdf | Leave policy | pages 12-13\n" in content


def rate_limited():
    response = httpx.Response(429, request=httpx.Request("POST", "https://llm.test"))
    return openai.RateLimitError("slow down", response=response, body=None)


def reply(content):
    return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])


@pytest.mark.parametrize(
    "outcome,status,code",
    [
        (rate_limited(), 429, "AI_BUSY"),
        (RuntimeError("private prompt"), 502, "AI_ERROR"),
        (reply(""), 502, "AI_ERROR"),
        (reply(None), 502, "AI_ERROR"),
    ],
)
def test_llm_failures(project, web, session, monkeypatch, caplog, outcome, status, code):
    client = MagicMock()
    create = client.chat.completions.create
    if isinstance(outcome, Exception):
        create.side_effect = outcome
    else:
        create.return_value = outcome
    monkeypatch.setattr(llm.openai, "OpenAI", lambda **options: client)
    monkeypatch.setattr(answer, "embed_question", lambda text, key: [0.0] * 384)

    response = ask(web, session, "Days?")

    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert project.tables["messages"] == []
    assert "private prompt" not in response.text + caplog.text
    options = create.call_args.kwargs
    assert (options["temperature"], options["max_tokens"]) == (0, 1500)


def test_the_answer_is_returned_even_if_saving_fails(project, web, session, model):
    project.insert_error = RuntimeError("down")

    response = ask(web, session, "Days?")

    assert response.status_code == 200
    assert response.json()["id"] is None and response.json()["answer"] == "Ten days [1]."


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001])
def test_bad_questions(project, web, session, model, question):
    assert ask(web, session, question).status_code == 400
    assert model.sent == []


def test_history_is_newest_first(project, web, session, model):
    ask(web, session, "First?")
    ask(web, session, "Second?")

    body = web.get(f"/api/sessions/{session['id']}/messages", headers=A).json()

    assert [m["question"] for m in body["items"]] == ["Second?", "First?"]
    assert body["total"] == 2 and body["items"][0]["sources"][0]["number"] == 1


def test_another_users_session_is_not_found(project, web, session, model):
    url = f"/api/sessions/{session['id']}/messages"

    assert ask(web, session, "Days?", headers=B).status_code == 404
    assert web.get(url, headers=B).status_code == 404
    assert model.sent == [] and project.searches == []


def fake_embeddings(monkeypatch, outcome=None):
    """Records how OpenAI was called. `outcome` is an error for embeddings."""
    client, made = MagicMock(), []
    create = client.embeddings.create
    create.side_effect = outcome or (
        lambda **options: SimpleNamespace(data=[SimpleNamespace(index=0, embedding=[0.0] * 384)])
    )
    client.chat.completions.create.return_value = reply("Ten [1].")
    monkeypatch.setattr(llm.openai, "OpenAI", lambda **options: made.append(options) or client)
    return made, create


def test_the_question_is_embedded_as_typed_with_the_apps_key(project, web, session, monkeypatch):
    made, create = fake_embeddings(monkeypatch)

    assert ask_own(web, session).status_code == 200

    # The first client embeds; the user's own key only goes to their chat model
    assert made[0]["api_key"] == "test-openai-key" and made[0]["base_url"] == embedding.BASE_URL
    assert (made[0]["timeout"], made[0]["max_retries"]) == (10, 0)
    assert made[1]["api_key"] == OWN["api_key"]
    assert create.call_args.kwargs == {
        "model": "text-embedding-3-small", "input": ["Days?"], "dimensions": 384,
    }


@pytest.mark.parametrize("path", ["chat", "chat/stream"])
@pytest.mark.parametrize(
    "failure,status,code",
    [(rate_limited, 429, "AI_BUSY"), (lambda: RuntimeError("private words"), 502, "AI_ERROR")],
)
@pytest.mark.parametrize("own", [False, True])
def test_an_embedding_failure_is_reported_like_an_llm_one(
    project, web, session, monkeypatch, caplog, path, failure, status, code, own
):
    fake_embeddings(monkeypatch, failure())
    body = {"question": "Days?", **({"model": OWN} if own else {})}

    response = web.post(f"/api/sessions/{session['id']}/{path}", headers=A, json=body)

    assert (response.status_code, response.json()["error"]["code"]) == (status, code)
    assert project.tables["messages"] == [] and project.searches == []
    assert "private words" not in response.text + caplog.text


OWN = {"provider": "anthropic", "name": "claude-sonnet-5-6", "api_key": "sk-private-key"}


def ask_own(web, session, model=OWN):
    url = f"/api/sessions/{session['id']}/chat"
    return web.post(url, headers=A, json={"question": "Days?", "model": model})


def fake_openai(monkeypatch, outcome):
    """Records how the client was made. `outcome` is a reply or an error."""
    client, made = MagicMock(), []
    create = client.chat.completions.create
    if isinstance(outcome, Exception):
        create.side_effect = outcome
    else:
        create.return_value = outcome
    monkeypatch.setattr(llm.openai, "OpenAI", lambda **options: made.append(options) or client)
    monkeypatch.setattr(answer, "embed_question", lambda text, key: [0.0] * 384)
    return made, create


@pytest.mark.parametrize("provider", list(llm.PROVIDERS))
def test_own_key_goes_to_that_provider_only(project, web, session, monkeypatch, provider):
    made, create = fake_openai(monkeypatch, reply("Ten [1]."))

    response = ask_own(web, session, {**OWN, "provider": provider})

    assert response.status_code == 200 and "sk-private-key" not in response.text
    assert made[0]["base_url"] == llm.PROVIDERS[provider]
    assert made[0]["api_key"] == "sk-private-key"
    assert create.call_args.kwargs["model"] == "claude-sonnet-5-6"
    assert "temperature" not in create.call_args.kwargs
    assert "sk-private-key" not in str(project.tables["messages"])


def test_own_key_does_not_use_the_free_questions(project, web, session, monkeypatch):
    fake_openai(monkeypatch, reply("Ten [1]."))

    ask_own(web, session)

    assert limits.questions.total("user-a") == 0


def test_a_rejected_key_is_reported_without_signing_out(project, web, session, monkeypatch, caplog):
    failed = httpx.Response(401, request=httpx.Request("POST", "https://llm.test"))
    error = openai.AuthenticationError("bad sk-private-key", response=failed, body=None)
    fake_openai(monkeypatch, error)

    response = ask_own(web, session)

    assert (response.status_code, response.json()["error"]["code"]) == (400, "MODEL_ERROR")
    assert "sk-private-key" not in response.text + caplog.text


@pytest.mark.parametrize(
    "change",
    [{"provider": "other"}, {"name": "a b"}, {"api_key": ""}, {"api_key": "sk-private key"}],
)
def test_bad_model_choice(project, web, session, model, change):
    response = ask_own(web, session, {**OWN, **change})

    assert response.status_code == 400 and "sk-private" not in response.text
    assert model.sent == []
