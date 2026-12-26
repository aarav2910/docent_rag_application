"""Split a parsed document into chunks ready for embedding.

Run `python -m rag.chunking <file>` to print the chunks of a local file.
"""

import sys
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from docling_core.transforms.chunker.hierarchical_chunker import (
    ChunkingDocSerializer,
    ChunkingSerializerProvider,
)
from docling_core.transforms.chunker.hybrid_chunker import HybridChunker
from docling_core.transforms.chunker.tokenizer.huggingface import HuggingFaceTokenizer
from docling_core.transforms.serializer.markdown import MarkdownTableSerializer
from docling_core.types.doc import DoclingDocument
from transformers import AutoTokenizer

# Only used to count tokens, so that chunks stay a good size for search
TOKENIZER_MODEL = "BAAI/bge-small-en-v1.5"
MAX_TOKENS = 400
NAME_CHARS = 100


@dataclass
class Chunk:
    """One row of the chunks table, without the ids and the embedding."""

    chunk_index: int
    text: str
    embed_text: str
    heading_path: list[str] | None
    page_start: int | None
    page_end: int | None


class NoTextError(ValueError):
    """The file has nothing to chunk, so trying again will not help."""


class MarkdownTables(ChunkingSerializerProvider):
    """Write tables as Markdown, so large ones are split between rows."""

    def get_serializer(self, doc):
        return ChunkingDocSerializer(doc=doc, table_serializer=MarkdownTableSerializer())


@lru_cache(maxsize=1)
def _chunker() -> HybridChunker:
    tokenizer = HuggingFaceTokenizer(
        tokenizer=AutoTokenizer.from_pretrained(TOKENIZER_MODEL),
        max_tokens=MAX_TOKENS,
    )
    return HybridChunker(
        tokenizer=tokenizer,
        merge_peers=True,
        repeat_table_header=True,
        serializer_provider=MarkdownTables(),
    )


def _clean(text: str) -> str:
    """Postgres rejects the NUL character."""
    return text.replace("\x00", "")


def chunk_document(document: DoclingDocument) -> list[Chunk]:
    """Chunks in document order. Raises NoTextError if there are none."""
    chunker = _chunker()
    chunks = []
    for chunk in chunker.chunk(document):
        text = _clean(chunk.text)
        if not text.strip():
            continue
        pages = [prov.page_no for item in chunk.meta.doc_items for prov in item.prov]
        headings = [_clean(heading) for heading in chunk.meta.headings or []]
        chunks.append(
            Chunk(
                chunk_index=len(chunks),
                text=text,
                embed_text=_clean(chunker.contextualize(chunk)),
                heading_path=headings or None,
                page_start=min(pages, default=None),
                page_end=max(pages, default=None),
            )
        )
    if not chunks:
        raise NoTextError("No text found in this file")
    return chunks


def add_file_name(chunks: list, file_name: str) -> None:
    """Put the document's name above each chunk's search text, so that a search
    can tell which document it is from. `text`, shown as the source, is unchanged."""
    # The extension goes, and so does any line break inside the name
    name = " ".join(file_name.rsplit(".", 1)[0].split())[:NAME_CHARS]
    for chunk in chunks:
        chunk.embed_text = f"{name}\n{chunk.embed_text}"


def main() -> int:
    from rag.doc_parsing import parse_document

    if len(sys.argv) != 2:
        print("Usage: python -m rag.chunking <file>", file=sys.stderr)
        return 2
    chunks = chunk_document(parse_document(Path(sys.argv[1])))
    count = _chunker().tokenizer.count_tokens
    for chunk in chunks:
        print(
            f"--- chunk {chunk.chunk_index} | {count(chunk.embed_text)} tokens"
            f" | pages {chunk.page_start}-{chunk.page_end} | {chunk.heading_path}"
        )
        print(chunk.text)
    print(f"{len(chunks)} chunks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
