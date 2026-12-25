"""Turn uploaded documents into searchable chunks.

    python -m worker.ingest          keep running; check for new documents every 5 seconds
    python -m worker.ingest --once   process everything waiting, then stop
"""

import argparse
import logging
import shutil
import signal
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

from docling.exceptions import ConversionError
from pypdfium2 import PdfiumError

from worker import db
from worker import storage
from rag.chunking import NoTextError, chunk_document
from rag.doc_parsing import parse_document
from rag.embedding import EMBEDDING_MODEL, embed

POLL_SECONDS = 5
TEMP_PREFIX = "rag-ingest-"
NAME_CHARS = 100
log = logging.getLogger("ingest")


class BadFile(Exception):
    """The file itself is the problem. The message is shown to the user."""


def extract_chunks(path: Path) -> list:
    """Parse and chunk a file, turning errors about the file into BadFile."""
    if path.stat().st_size == 0:
        raise BadFile("This file is empty.")
    try:
        return chunk_document(parse_document(path))
    except NoTextError as error:
        raise BadFile("No text found in this file.") from error
    except UnicodeDecodeError as error:
        raise BadFile("This text file is not saved as UTF-8.") from error
    except PdfiumError as error:
        if "password" in str(error).lower():
            raise BadFile("This file is password-protected.") from error
        raise BadFile("This file is damaged and could not be opened.") from error
    except ConversionError as error:
        raise BadFile("This file is damaged, password-protected or unsupported.") from error


def add_file_name(chunks: list, file_name: str) -> None:
    """Put the document's name above each chunk's search text, so that a search
    can tell which document it is from. `text`, shown as the source, is unchanged."""
    # The extension goes, and so does any line break inside the name
    name = " ".join(file_name.rsplit(".", 1)[0].split())[:NAME_CHARS]
    for chunk in chunks:
        chunk.embed_text = f"{name}\n{chunk.embed_text}"


def remove_leftovers() -> None:
    """Delete downloads left behind by a worker that was killed.

    Only safe while one worker runs on this computer.
    """
    for folder in Path(tempfile.gettempdir()).glob(f"{TEMP_PREFIX}*"):
        shutil.rmtree(folder, ignore_errors=True)


def process(doc: dict) -> tuple[int, str]:
    """Handle one claimed document. Returns (number of chunks, result)."""
    try:
        if Path(doc["file_name"]).suffix.lower() not in storage.EXTENSIONS:
            raise BadFile("This file type is not supported.")
        # The folder is removed however this block ends
        with tempfile.TemporaryDirectory(prefix=TEMP_PREFIX) as folder:
            ids = {"id": str(doc["id"]), "owner_id": str(doc["owner_id"])}
            path = storage.download_document({**doc, **ids}, Path(folder))
            chunks = extract_chunks(path)
        add_file_name(chunks, doc["file_name"])
        vectors = embed([chunk.embed_text for chunk in chunks], db.openai_api_key())
        if not db.save(doc, chunks, vectors, EMBEDDING_MODEL):
            return 0, "skipped (deleted or taken over)"
        return len(chunks), "ready"
    except BadFile as error:
        log_error(doc, error.__cause__ or error)
        return 0, record_failure(doc, str(error), retry=False)
    except Exception as error:  # one failed document must not stop the worker
        log_error(doc, error)
        message = "Something went wrong while processing this file."
        return 0, record_failure(doc, message, retry=True)


def record_failure(doc: dict, message: str, retry: bool) -> str:
    try:
        status = db.mark_failed(doc, message, retry)
    except Exception as error:  # the lease runs out later and frees the document
        log_error(doc, error)
        return "error not recorded"
    if status is None:
        return "skipped (deleted or taken over)"
    return "will retry" if status == "uploaded" else f"failed: {message}"


def log_error(doc: dict, error: BaseException) -> None:
    """Log where it went wrong. Only the first line of the message is kept,
    because later lines can quote the document (Postgres does, for a bad row)."""
    lines = str(error).splitlines()
    log.error(
        "document %s: %s: %s\n%s",
        doc["id"],
        type(error).__name__,
        lines[0][:300] if lines else "",
        "".join(traceback.format_tb(error.__traceback__)).rstrip(),
    )


def run(once: bool, stop: threading.Event) -> int:
    """Process documents until told to stop, or until none wait if `once`."""
    while not stop.is_set():
        try:
            doc = db.claim()
        except Exception as error:
            lines = str(error).splitlines()
            log.error("Could not check for documents: %s", lines[0] if lines else error)
            if once:
                return 1
            stop.wait(POLL_SECONDS)
            continue
        if doc is None:
            if once:
                break
            stop.wait(POLL_SECONDS)
            continue
        started = time.monotonic()
        count, result = process(doc)
        seconds = time.monotonic() - started
        print(f"{doc['file_name']!s} | {count} chunks | {seconds:.1f}s | {result}", flush=True)
        if result == "will retry":
            # Without a pause, a short outage would use up all three attempts at once
            stop.wait(POLL_SECONDS)
    return 0


def quiet_libraries() -> None:
    """Keep the output to one line per document."""
    import warnings

    from huggingface_hub.utils import disable_progress_bars
    from transformers.utils import logging as transformers_logging

    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    warnings.filterwarnings("ignore")
    disable_progress_bars()
    transformers_logging.set_verbosity_error()
    transformers_logging.disable_progress_bar()
    for name in ("docling", "docling_core", "RapidOCR", "huggingface_hub"):
        logging.getLogger(name).setLevel(logging.CRITICAL)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--once", action="store_true", help="stop when nothing is waiting")
    args = parser.parse_args()
    quiet_libraries()

    try:  # fail now, not on the first document, if the settings are missing
        db.database_url()
        db.openai_api_key()
        storage.get_client()
    except RuntimeError as error:
        print(error, file=sys.stderr)
        return 1
    remove_leftovers()

    stop = threading.Event()

    def finish_then_stop(*_):
        print("Stopping after the current document. Press Ctrl+C again to quit now.")
        stop.set()
        signal.signal(signal.SIGINT, signal.default_int_handler)

    signal.signal(signal.SIGINT, finish_then_stop)
    if not args.once:
        print("Waiting for documents. Press Ctrl+C to stop.", flush=True)
    return run(args.once, stop)


if __name__ == "__main__":
    sys.exit(main())
