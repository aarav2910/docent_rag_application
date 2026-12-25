"""Answer a question from the documents of one session, with sources.

question -> load memory -> rewrite a follow-up -> embed
         -> search by meaning and words -> LLM -> answer

See .claude/specs/naive-rag.md and advanced-rag.md.
"""

from collections.abc import Iterator

from pydantic import SecretStr
from supabase import Client

from rag.embedding import embed_question
from rag.llm import LLMSettings, ask_llm, stream_llm
from rag.memory import load_memory, search_text
from rag.prompt import build_messages, cite

SOURCES = 5
# Asked of the search, so both kinds look further before they are merged
CANDIDATES = 30
NOTHING_FOUND = "I couldn't find any processed documents in this session."


def prepare(
    client: Client,
    settings: LLMSettings,
    embedding_key: SecretStr,
    session_id: str,
    question: str,
) -> tuple[list[dict], list[dict]]:
    """Return what to send the LLM and the chunks in it, both empty if nothing was
    found. `client` acts as the signed-in user. `settings` is the model that answers,
    perhaps the user's own; `embedding_key` is always the app's."""
    memory = load_memory(client, session_id)
    query = search_text(settings, memory, question)
    found = client.rpc(
        "hybrid_search",
        {
            "p_session_id": session_id,
            "p_query_embedding": embed_question(query, embedding_key),
            "p_query_text": query,
            "p_match_count": CANDIDATES,
        },
    ).execute()
    chunks = found.data[:SOURCES]
    if not chunks:
        return [], []
    return build_messages(memory, chunks, question), chunks


def answer_question(
    client: Client,
    settings: LLMSettings,
    embedding_key: SecretStr,
    session_id: str,
    question: str,
) -> tuple[str, list[dict]]:
    """Return the answer and its sources."""
    messages, chunks = prepare(client, settings, embedding_key, session_id, question)
    if not chunks:
        return NOTHING_FOUND, []
    return cite(ask_llm(settings, messages), chunks)


def stream_answer(
    settings: LLMSettings, messages: list[dict], chunks: list[dict]
) -> Iterator[str | tuple[str, list[dict]]]:
    """Yield the answer's text in pieces, then (answer, sources) with the citations
    cleaned. Takes what `prepare` returned."""
    if not chunks:
        yield NOTHING_FOUND, []
        return
    pieces = []
    for piece in stream_llm(settings, messages):
        pieces.append(piece)
        yield piece
    yield cite("".join(pieces), chunks)
