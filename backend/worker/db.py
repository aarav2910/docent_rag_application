"""Database work for the ingestion worker: claim, save and mark failed.

This connects straight to Postgres, which ignores all access rules. Every
function opens its own connection and closes it again, so that none is held
while a document is downloaded, parsed and embedded.
"""

import os
from pathlib import Path

import psycopg
from dotenv import load_dotenv
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from pydantic import SecretStr

from rag.simple_chunking import Chunk

HERE = Path(__file__).resolve().parent
MAX_ATTEMPTS = 3
LEASE_MINUTES = 15
CRASHED = "Processing stopped unexpectedly. Please upload the file again."


def database_url() -> str:
    load_dotenv(HERE / ".env")
    url = os.environ.get("DATABASE_URL")
    if not url:
        raise RuntimeError("Set DATABASE_URL in worker/.env")
    return url


def openai_api_key() -> SecretStr:
    load_dotenv(HERE / ".env")
    key = os.environ.get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Set OPENAI_API_KEY in worker/.env")
    return SecretStr(key)


def connect() -> psycopg.Connection:
    """A connection that commits when its `with` block ends without an error."""
    return psycopg.connect(database_url(), connect_timeout=15)


def claim() -> dict | None:
    """Take the oldest waiting document, or return None if there is none.

    Returns id, owner_id, file_name and attempts. The attempts value identifies
    this claim, and save() and mark_failed() need it.
    """
    with connect() as conn:
        conn.execute(
            """
            update documents
            set status = 'failed', lease_until = null, error = %s
            where status = 'processing' and attempts >= %s and lease_until < now()
            """,
            (CRASHED, MAX_ATTEMPTS),
        )
        return (
            conn.cursor(row_factory=dict_row)
            .execute(
                """
                update documents
                set status = 'processing', attempts = attempts + 1,
                    lease_until = now() + make_interval(mins => %s), error = null
                where id = (
                  select id from documents
                  where attempts < %s
                    and (status = 'uploaded'
                         or (status = 'processing' and lease_until < now()))
                  order by created_at
                  for update skip locked limit 1
                )
                returning id, owner_id, file_name, attempts
                """,
                (LEASE_MINUTES, MAX_ATTEMPTS),
            )
            .fetchone()
        )


def save(doc: dict, chunks: list[Chunk], vectors, model: str) -> bool:
    """Store the chunks and mark the document ready, all or nothing.

    Returns False, and changes nothing, if this claim no longer holds: the
    document was deleted or another worker has taken it.
    """
    with connect() as conn:
        register_vector(conn)
        updated = conn.execute(
            """
            update documents
            set status = 'ready', chunk_count = %(count)s, embedding_model = %(model)s,
                lease_until = null, error = null
            where id = %(id)s and status = 'processing' and attempts = %(attempts)s
            """,
            {"count": len(chunks), "model": model, "id": doc["id"], "attempts": doc["attempts"]},
        )
        if updated.rowcount == 0:
            conn.rollback()
            return False
        conn.execute("delete from chunks where document_id = %s", (doc["id"],))
        conn.cursor().executemany(
            """
            insert into chunks (document_id, owner_id, chunk_index, text, embed_text,
                                heading_path, page_start, page_end, embedding)
            values (%s, %s, %s, %s, %s, %s, %s, %s, %s)
            """,
            [
                (
                    doc["id"],
                    doc["owner_id"],
                    chunk.chunk_index,
                    chunk.text,
                    chunk.embed_text,
                    chunk.heading_path,
                    chunk.page_start,
                    chunk.page_end,
                    vector,
                )
                for chunk, vector in zip(chunks, vectors, strict=True)
            ],
        )
    return True


def mark_failed(doc: dict, message: str, retry: bool) -> str | None:
    """Record that this attempt did not work. `message` is shown to the user.

    With retry, the document goes back to 'uploaded' until its attempts run out.
    Returns the new status, or None if this claim no longer holds.
    """
    with connect() as conn:
        row = conn.execute(
            """
            update documents
            set status = case when %(retry)s and attempts < %(max)s
                              then 'uploaded' else 'failed' end,
                lease_until = null, error = %(message)s
            where id = %(id)s and status = 'processing' and attempts = %(attempts)s
            returning status
            """,
            {
                "retry": retry,
                "max": MAX_ATTEMPTS,
                "message": message,
                "id": doc["id"],
                "attempts": doc["attempts"],
            },
        ).fetchone()
    return row[0] if row else None
