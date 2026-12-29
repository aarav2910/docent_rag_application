"""Read PDF, DOCX, Markdown and text files into lines, without Docling."""

import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class Line:
    text: str
    page: int | None = None  # only PDFs have pages
    heading: int | None = None  # the level, if the line is a heading


class ScannedPdfError(ValueError):
    """The PDF has no text to read."""


class DamagedFileError(ValueError):
    """The file could not be opened."""


def _clean(text: str) -> str:
    """Postgres rejects NUL, and a lone surrogate is not valid Unicode."""
    text = text.replace("\x00", "").replace("\ufffe", "")
    return text.encode("utf-8", "ignore").decode("utf-8")


def _join_split_words(lines: list[str]) -> list[str]:
    """Move the rest of a word that was split with a hyphen up to its first half."""
    joined: list[str] = []
    for line in lines:
        if joined and re.search(r"[^\W\d_]-$", joined[-1]) and line[:1].islower():
            rest = line.split(" ", 1)
            joined[-1] = joined[-1][:-1] + rest[0]
            line = rest[1] if len(rest) > 1 else ""
        if line:
            joined.append(line)
    return joined


def _read_pdf(path: Path) -> list[Line]:
    import pypdfium2 as pdfium

    lines = []
    pdf = pdfium.PdfDocument(path)
    try:
        for index in range(len(pdf)):
            # Closed page by page, or a long PDF fills the memory
            page = pdf[index]
            textpage = page.get_textpage()
            text = textpage.get_text_range()
            textpage.close()
            page.close()
            # PDFium writes these where it split a word over two lines
            text = _clean(re.sub(r"[\x02\ufffe](\r?\n)?", "", text))
            found = [line.strip() for line in text.splitlines() if line.strip()]
            lines += [Line(line, page=index + 1) for line in _join_split_words(found)]
    finally:
        pdf.close()
    if not lines:
        raise ScannedPdfError("The PDF has no text")
    return lines


def _read_docx(path: Path) -> list[Line]:
    from docx import Document
    from docx.table import Table

    try:
        document = Document(path)
        lines = []
        for block in document.iter_inner_content():
            if isinstance(block, Table):
                for row in block.rows:
                    # A merged cell is listed once for each column it covers
                    cells = []
                    for cell in row.cells:
                        if not cells or cell._tc is not cells[-1]._tc:
                            cells.append(cell)
                    texts = [" ".join(_clean(cell.text).split()) for cell in cells]
                    if any(texts):
                        lines.append(Line("| " + " | ".join(texts) + " |"))
                continue
            text = " ".join(_clean(block.text).split())
            if not text:
                continue
            style = (block.style.name if block.style else None) or ""
            match = re.match(r"Heading (\d)", style)
            level = int(match.group(1)) if match else 0 if style == "Title" else None
            lines.append(Line(text, heading=level))
        return lines
    except Exception as error:  # a broken file fails in many different ways
        raise DamagedFileError("Could not open the Word file") from error


def _read_markdown(text: str) -> list[Line]:
    lines = []
    fence = None  # the marks that opened the code block we are in
    for raw in text.splitlines():
        line = raw.rstrip()
        marks = re.match(r"\s*(`{3,}|~{3,})", line)
        if marks:
            if fence is None:
                fence = marks.group(1)
            elif marks.group(1).startswith(fence):
                fence = None
        heading = None if fence else re.match(r" {0,3}(#{1,6})\s+(.*?)(\s+#+)?$", line)
        if heading and heading.group(2):
            lines.append(Line(heading.group(2), heading=len(heading.group(1))))
        elif line.strip():
            lines.append(Line(line))
    return lines


def read_lines(path: Path) -> list[Line]:
    """The file's lines in order, without the empty ones."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return _read_pdf(path)
    if suffix == ".docx":
        return _read_docx(path)
    if suffix not in {".md", ".txt"}:
        raise ValueError(f"Unsupported file type: {suffix}")
    text = _clean(path.read_text(encoding="utf-8-sig"))
    if suffix == ".md":
        return _read_markdown(text)
    return [Line(line.rstrip()) for line in text.splitlines() if line.strip()]
