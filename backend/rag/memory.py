"""Short-term memory: the last few exchanges of one session."""

from supabase import Client

from rag.prompt import remove_citations

EXCHANGES = 5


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


def search_text(memory: list[dict], question: str) -> str:
    """Include the previous question, so "What about interns?" finds its topic."""
    return f"{memory[-1]['question']} {question}" if memory else question
