"""Load the chosen papers into the local database.

    python -m eval.load            load what is not loaded yet, asking before it costs
    python -m eval.load --reload   empty the local database and load everything again
    python -m eval.load --yes      continue without asking
"""

import argparse
import json
import logging
import sys
import time
import uuid
from pathlib import Path

import numpy as np
import tiktoken
from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
)
from pypdf import PdfReader

from eval import config, database
from eval.dataset import pdf_path
from rag.chunking import NoTextError, add_file_name, chunk_document
from rag.embedding import embed, embed_question
from rag.llm import AIBusy
from worker import db

# A rate limit that outlasts the app's own retries
BUSY_WAIT_SECONDS = 60
BUSY_ATTEMPTS = 5


def document_id(paper: str) -> uuid.UUID:
    return uuid.uuid5(uuid.NAMESPACE_URL, f"eval/{paper}")


def to_document(paper: str, path: Path) -> DoclingDocument:
    """One text item for each page that has text. No images and no OCR."""
    document = DoclingDocument(name=paper)
    for number, page in enumerate(PdfReader(path).pages, start=1):
        # pypdf can return halves of a character pair, which nothing accepts
        text = page.extract_text().encode("utf-8", "replace").decode()
        if not text.replace("\x00", "").strip():
            continue
        document.add_text(
            label=DocItemLabel.PARAGRAPH,
            text=text,
            prov=ProvenanceItem(
                page_no=number,
                bbox=BoundingBox(l=0, t=0, r=1, b=1),  # pypdf gives no position
                charspan=(0, len(text)),
            ),
        )
    return document


def chunks_of(paper: str) -> list:
    """The app's chunks, with the paper id above each one's search text."""
    chunks = chunk_document(to_document(paper, pdf_path(paper)))
    add_file_name(chunks, f"{paper}.pdf")
    return chunks


def loaded_papers() -> set[uuid.UUID]:
    with db.connect() as conn:
        rows = conn.execute("select id from documents where status = 'ready'").fetchall()
    return {row[0] for row in rows}


def store(paper: str, chunks: list, vectors: np.ndarray) -> None:
    doc = {"id": document_id(paper), "owner_id": config.USER_ID, "attempts": 1}
    with db.connect() as conn:
        # `save` only accepts a row that is being processed
        conn.execute(
            "insert into documents (id, owner_id, session_id, file_name, status, attempts)"
            " values (%s, %s, %s, %s, 'processing', 1)"
            " on conflict (id) do update set status = 'processing', attempts = 1",
            (doc["id"], config.USER_ID, config.SESSION_ID, f"{paper}.pdf"),
        )
    if not db.save(doc, chunks, vectors, config.EMBEDDING_MODEL):
        raise RuntimeError(f"Could not save {paper}")


def embed_patiently(texts: list[str], key) -> np.ndarray:
    for attempt in range(1, BUSY_ATTEMPTS + 1):
        try:
            return embed(texts, key)
        except AIBusy:
            if attempt == BUSY_ATTEMPTS:
                raise
            time.sleep(BUSY_WAIT_SECONDS)


def count_tokens(texts: list[str]) -> int:
    encoding = tiktoken.encoding_for_model(config.EMBEDDING_MODEL)
    return sum(len(tokens) for tokens in encoding.encode_batch(texts, disallowed_special=()))


def agreed(yes: bool) -> bool:
    if yes:
        return True
    try:
        return input("Continue? [y/N] ").strip().lower() == "y"
    except EOFError:  # nobody is there to ask
        return False


def load(papers: list[str], reload: bool, yes: bool) -> bool:
    """False if the user chose not to continue."""
    done = set() if reload else loaded_papers()
    waiting = [paper for paper in papers if document_id(paper) not in done]
    print(f"{len(papers) - len(waiting)} papers already loaded, {len(waiting)} to load")
    chunks, no_text = {}, []
    for number, paper in enumerate(waiting, start=1):
        try:
            chunks[paper] = chunks_of(paper)
        except NoTextError:
            no_text.append(paper)
        except Exception as error:  # a damaged PDF must not stop the rest
            no_text.append(paper)
            print(f"{paper}: could not be read ({type(error).__name__})")
        print(f"read {number}/{len(waiting)} {paper}", flush=True)
    if no_text:
        print(f"Papers with no text ({len(no_text)}): {', '.join(no_text)}")
    if not chunks:
        if reload:
            raise RuntimeError("No paper could be read, so the database was left as it is.")
        return True
    texts = [chunk.embed_text for found in chunks.values() for chunk in found]
    tokens = count_tokens(texts)
    cost = tokens / 1_000_000 * config.EMBEDDING_PRICE
    print(f"{len(texts)} chunks, {tokens:,} tokens to embed: about ${cost:.3f}")
    if not agreed(yes):
        print("Nothing was embedded.")
        return False
    key = database.openai_api_key()
    if reload:
        database.empty()
        database.create_session()
    for number, (paper, found) in enumerate(chunks.items(), start=1):
        store(paper, found, embed_patiently([chunk.embed_text for chunk in found], key))
        print(f"loaded {number}/{len(chunks)} {paper}", flush=True)
    return True


def sample(manifest: dict) -> None:
    """Search one question, to see that sensible chunks come back."""
    question = manifest["questions"][0]
    vector = np.array(embed_question(question["query"], database.openai_api_key()), np.float32)
    with db.connect() as conn:
        rows = conn.execute(
            "select file_name, page_start, text from hybrid_search(%s, %s::vector, %s, 30) limit 5",
            (config.SESSION_ID, "[" + ",".join(map(str, vector)) + "]", question["query"]),
        ).fetchall()
    print(f"\nSample question (paper {question['doc_id']}): {question['query']}")
    for file_name, page, text in rows:
        print(f"- {file_name} page {page}: {' '.join(text.split())[:150]}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--reload", action="store_true", help="empty the database first")
    parser.add_argument("--yes", action="store_true", help="do not ask before embedding")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("pypdf").setLevel(logging.ERROR)

    if not config.MANIFEST.exists():
        print("Run `python -m eval.dataset` first.", file=sys.stderr)
        return 1
    manifest = json.loads(config.MANIFEST.read_text(encoding="utf-8"))
    papers = manifest["answer_papers"] + manifest["distractor_papers"]
    try:
        database.start()
        database.create_session()
        if not load(papers, args.reload, args.yes):
            return 0
        print(f"{len(loaded_papers())} of {len(papers)} papers are ready")
        sample(manifest)
    except Exception as error:
        print(f"{type(error).__name__}: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
