"""Fetches uploaded documents for the parsing and chunking step.

Run `python -m worker.storage` to download the waiting files into downloads/.
It does not change their status.
"""

import os
import sys
from functools import lru_cache
from pathlib import Path
from uuid import UUID

from dotenv import load_dotenv
from supabase import Client, create_client

HERE = Path(__file__).resolve().parent
BUCKET = "documents"
EXTENSIONS = {".pdf", ".docx", ".txt", ".md"}


@lru_cache
def get_client() -> Client:
    """Client using the secret key, which ignores all access rules."""
    load_dotenv(HERE / ".env")
    url = os.environ.get("SUPABASE_URL")
    key = os.environ.get("SUPABASE_SECRET_KEY")
    if not url or not key:
        raise RuntimeError("Set SUPABASE_URL and SUPABASE_SECRET_KEY in worker/.env")
    return create_client(url, key)


def list_uploaded(limit: int = 10) -> list[dict]:
    """Oldest documents with status 'uploaded'."""
    response = (
        get_client()
        .table("documents")
        .select("*")
        .eq("status", "uploaded")
        .order("created_at")
        .limit(limit)
        .execute()
    )
    return response.data


def download_document(doc: dict, folder: Path) -> Path:
    """Save the file as {folder}/{id}{extension} and return the path."""
    # Parsing as UUIDs guarantees neither value can contain a path.
    owner_id = str(UUID(doc["owner_id"]))
    document_id = str(UUID(doc["id"]))
    # Only the extension is taken from the user's file name.
    extension = Path(doc["file_name"]).suffix.lower()
    if extension not in EXTENSIONS:
        raise ValueError(f"Unsupported file type: {extension or 'none'}")

    data = get_client().storage.from_(BUCKET).download(f"{owner_id}/{document_id}")
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{document_id}{extension}"
    path.write_bytes(data)
    return path


def main() -> int:
    try:
        documents = list_uploaded(limit=1000)
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    if not documents:
        print("No files are waiting.")
    failures = 0
    for doc in documents:
        try:
            path = download_document(doc, HERE / "downloads")
            print(f"{doc['file_name']} -> {path}")
        except Exception as error:  # one bad file must not stop the others
            failures += 1
            print(f"{doc['file_name']}: failed: {error}", file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
