"""Short-term memory: the last few exchanges of one session."""

from supabase import Client

from rag.llm import AIError, LLMSettings, ask_llm
from rag.prompt import remove_citations, rewrite_messages

EXCHANGES = 5
REWRITE_TIMEOUT_SECONDS = 10


def load_memory(client: Client, session_id: str) -> list[dict]:
    """The last exchanges as {"question", "answer"}, oldest first."""
    rows = (
        client.table("messages")
        .select("question, answer")
        .eq("session_id", session_id)
        .order("created_at", desc=True)
        .limit(EXCHANGES)
        .execute()
    )
    # Old source numbers point to old sources, so they are removed
    return [
        {"question": row["question"], "answer": remove_citations(row["answer"])}
        for row in reversed(rows.data)
    ]


def search_text(settings: LLMSettings, memory: list[dict], question: str) -> str:
    """What to search for. A follow-up such as "What about interns?" is rewritten
    by the LLM to make sense alone."""
    if not memory:
        return question
    try:
        messages = rewrite_messages(memory, question)
        return ask_llm(settings, messages, timeout=REWRITE_TIMEOUT_SECONDS)
    except AIError:  # also raised for an empty reply. The answer must not fail here.
        # The previous question is the next best clue to the topic
        return f"{memory[-1]['question']} {question}"
