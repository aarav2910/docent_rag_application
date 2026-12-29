"""Split a file's lines into chunks ready for embedding, without Docling.

Run `python -m rag.simple_chunking <file>` to print the chunks of a local file.
"""

import re
import sys
from dataclasses import dataclass
from pathlib import Path

from rag.simple_parsing import Line, read_lines

MAX_CHARS = 1600
OVERLAP_CHARS = 200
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


def _length(lines: list[Line]) -> int:
    """The length of the lines once joined with line breaks."""
    return sum(len(line.text) + 1 for line in lines) - 1 if lines else 0


def _cut(line: Line) -> list[Line]:
    """Cut a too long line after a sentence, or at a space if there is none."""
    pieces = []
    text = line.text
    while len(text) > MAX_CHARS:
        window = text[: MAX_CHARS + 1]
        ends = [match.end() for match in re.finditer(r"[.!?](?=\s)", window)]
        end = ends[-1] if ends else window.rfind(" ")
        if end <= 0:
            end = MAX_CHARS  # one very long word
        pieces.append(Line(text[:end].rstrip(), line.page))
        text = text[end:].lstrip()
    pieces.append(Line(text, line.page))
    return pieces


def _overlap(lines: list[Line]) -> list[Line]:
    """The last whole lines of a chunk, to repeat at the start of the next."""
    start = len(lines)
    while start > 0 and _length(lines[start - 1 :]) <= OVERLAP_CHARS:
        start -= 1
    return lines[start:]


def _split(lines: list[Line]) -> list[list[Line]]:
    """Group the lines of one section into chunks."""
    chunks = []
    current: list[Line] = []
    new = False  # whether current holds more than repeated lines
    for line in (piece for line in lines for piece in _cut(line)):
        if new and _length(current + [line]) > MAX_CHARS:
            chunks.append(current)
            current = _overlap(current)
            new = False
        while current and _length(current + [line]) > MAX_CHARS:
            current = current[1:]
        current = current + [line]
        new = True
    if new:
        chunks.append(current)
    return chunks


def _sections(lines: list[Line]) -> list[tuple[list[str], list[Line]]]:
    """(headings above, lines) for each part of the file under one heading."""
    sections = []
    headings: list[Line] = []
    body: list[Line] = []
    used = True  # whether the last heading has text under it

    def close():
        if body:
            sections.append(([h.text for h in headings], body.copy()))
            body.clear()
        elif not used:  # a heading with nothing under it must not be lost
            last = headings[-1]
            sections.append(([h.text for h in headings[:-1]], [Line(last.text, last.page)]))

    for line in lines:
        if line.heading is None:
            body.append(line)
            used = True
            continue
        # A deeper heading keeps this one in its path, so it is not lost
        if body or (headings and line.heading <= headings[-1].heading):
            close()
        while headings and headings[-1].heading >= line.heading:
            headings.pop()
        headings.append(line)
        used = False
    close()
    return sections


def chunk_lines(lines: list[Line]) -> list[Chunk]:
    """Chunks in document order. Raises NoTextError if there are none."""
    chunks = []
    for headings, body in _sections(lines):
        for part in _split(body):
            text = "\n".join(line.text for line in part)
            pages = [line.page for line in part if line.page is not None]
            chunks.append(
                Chunk(
                    chunk_index=len(chunks),
                    text=text,
                    embed_text="\n".join([*headings, text]),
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
    if len(sys.argv) != 2:
        print("Usage: python -m rag.simple_chunking <file>", file=sys.stderr)
        return 2
    chunks = chunk_lines(read_lines(Path(sys.argv[1])))
    for chunk in chunks:
        print(
            f"--- chunk {chunk.chunk_index} | {len(chunk.text)} characters"
            f" | pages {chunk.page_start}-{chunk.page_end} | {chunk.heading_path}"
        )
        print(chunk.text)
    print(f"{len(chunks)} chunks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
