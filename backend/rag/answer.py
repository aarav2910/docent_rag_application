"""Answer a question from the documents of one session, with sources.

question -> load memory -> embed -> find closest chunks -> LLM -> answer

See .claude/specs/naive-rag.md.
"""

from supabase import Client

from rag.embedding import embed_question
from rag.llm import LLMSettings, ask_llm
from rag.memory import load_memory, search_text
from rag.prompt import build_messages, cite

SOURCES = 5
NOTHING_FOUND = "I couldn't find any processed documents in this session."


def answer_question(
    client: Client, settings: LLMSettings, session_id: str, question: str
) -> tuple[str, list[dict]]:
    """Return the answer and its sources. `client` acts as the signed-in user."""
    memory = load_memory(client, session_id)
    chunks = client.rpc(
        "match_chunks",
        {
            "p_session_id": session_id,
            "p_query_embedding": embed_question(search_text(memory, question)),
            "p_match_count": SOURCES,
        },
    ).execute()
    if not chunks.data:
        return NOTHING_FOUND, []
    answer = ask_llm(settings, build_messages(memory, chunks.data, question))
    return cite(answer, chunks.data)
