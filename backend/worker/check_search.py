"""Quick search from the command line, to check what was stored.

    python -m worker.check_search --document <id> "How many sick days do I get?"

It connects straight to the database, so it can read any user's document.
"""

import argparse
import sys
from uuid import UUID

import numpy as np
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row

from worker import db
from rag.embedding import embed_question
from rag.llm import AIError

RESULTS = 5


def search(document_id: UUID, question: str) -> list[dict]:
    """The chunks of one document closest to the question, best first."""
    vector = np.array(embed_question(question, db.openai_api_key()), dtype=np.float32)
    with db.connect() as conn:
        register_vector(conn)
        # Picking the document's chunks first gives an exact search. Going through
        # the HNSW index and filtering afterwards can return too few rows.
        return (
            conn.cursor(row_factory=dict_row)
            .execute(
                """
                with own as materialized (
                  select heading_path, page_start, page_end, text, embedding
                  from chunks where document_id = %(document)s
                )
                select 1 - (embedding <=> %(vector)s) as score,
                       heading_path, page_start, page_end, text
                from own
                order by embedding <=> %(vector)s
                limit %(limit)s
                """,
                {"document": document_id, "vector": vector, "limit": RESULTS},
            )
            .fetchall()
        )


def describe(result: dict) -> str:
    heading = " > ".join(result["heading_path"] or []) or "no heading"
    start, end = result["page_start"], result["page_end"]
    if start is None:
        pages = "no page numbers"
    else:
        pages = f"page {start}" if start == end else f"pages {start}-{end}"
    return f"score {result['score']:.3f} | {heading} | {pages}"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--document", required=True, type=UUID, help="document id")
    parser.add_argument("question")
    args = parser.parse_args()

    from worker.ingest import quiet_libraries

    quiet_libraries()
    try:
        results = search(args.document, args.question)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    except AIError:  # the reason is already logged
        print("Could not embed the question.", file=sys.stderr)
        return 1
    if not results:
        print("This document has no chunks. Check its id and that it is ready.")
        return 1
    for number, result in enumerate(results, start=1):
        print(f"\n{number}. {describe(result)}\n{result['text']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
