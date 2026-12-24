import tempfile
import unittest
from pathlib import Path

from docling_core.types.doc import (
    BoundingBox,
    DocItemLabel,
    DoclingDocument,
    ProvenanceItem,
    Size,
    TableCell,
    TableData,
)

from rag import chunking
from rag.doc_parsing import parse_document

HEADER = ["Employee", "Department", "Sick days", "Notes"]


def table_data(rows: int) -> TableData:
    grid = [HEADER] + [
        [f"Person {n}", f"Department {n}", str(n), "Carries over to the following year"]
        for n in range(1, rows + 1)
    ]
    cells = [
        TableCell(
            text=value,
            start_row_offset_idx=r,
            end_row_offset_idx=r + 1,
            start_col_offset_idx=c,
            end_col_offset_idx=c + 1,
            column_header=r == 0,
        )
        for r, row in enumerate(grid)
        for c, value in enumerate(row)
    ]
    return TableData(num_rows=len(grid), num_cols=len(HEADER), table_cells=cells)


def on_page(number: int, text: str) -> ProvenanceItem:
    box = BoundingBox(l=0, t=0, r=1, b=1)
    return ProvenanceItem(page_no=number, bbox=box, charspan=(0, len(text)))


def token_count(text: str) -> int:
    return chunking._chunker().tokenizer.count_tokens(text)


def cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


class ChunkingTest(unittest.TestCase):
    def test_large_table_splits_between_rows_and_repeats_the_header(self):
        document = DoclingDocument(name="table")
        document.add_heading("Leave balances")
        document.add_table(data=table_data(40))

        chunks = chunking.chunk_document(document)

        self.assertGreater(len(chunks), 1)
        seen = []
        for chunk in chunks:
            rows = [cells(line) for line in chunk.text.splitlines() if line.strip()]
            self.assertEqual(rows[0], HEADER)
            body = [row for row in rows[1:] if set("".join(row)) - {"-", ":"}]
            for row in body:
                self.assertEqual(len(row), len(HEADER), row)
                self.assertEqual(row[3], "Carries over to the following year")
            seen += [row[0] for row in body]
        self.assertEqual(seen, [f"Person {n}" for n in range(1, 41)])

    def test_no_embed_text_is_over_the_limit(self):
        document = DoclingDocument(name="long")
        document.add_heading("A fairly long heading about the annual leave policy")
        document.add_text(label=DocItemLabel.TEXT, text="Leave is approved in advance. " * 400)
        document.add_table(data=table_data(40))

        for chunk in chunking.chunk_document(document):
            self.assertLessEqual(token_count(chunk.embed_text), chunking.MAX_TOKENS)

    def test_keeps_headings_and_page_numbers(self):
        document = DoclingDocument(name="pages")
        for number in (1, 2, 3):
            document.add_page(page_no=number, size=Size(width=600, height=800))
        document.add_heading("Holidays", prov=on_page(1, "Holidays"))
        for number in (1, 2):
            text = f"Holiday rule on page {number}."
            document.add_text(label=DocItemLabel.TEXT, text=text, prov=on_page(number, text))
        document.add_heading("Sickness", prov=on_page(3, "Sickness"))
        text = "Call before nine."
        document.add_text(label=DocItemLabel.TEXT, text=text, prov=on_page(3, text))

        chunks = chunking.chunk_document(document)

        self.assertEqual([c.chunk_index for c in chunks], [0, 1])
        self.assertEqual(
            [(c.heading_path, c.page_start, c.page_end) for c in chunks],
            [(["Holidays"], 1, 2), (["Sickness"], 3, 3)],
        )
        self.assertIn("Holidays", chunks[0].embed_text)
        self.assertNotIn("Holidays", chunks[0].text)

    def test_txt_file_without_headings(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "notes.txt"
            path.write_text("First part.\n\nSecond part.", encoding="utf-8")
            chunks = chunking.chunk_document(parse_document(path))

        self.assertIn("First part.", chunks[0].text)
        self.assertIn("Second part.", chunks[-1].text)
        for chunk in chunks:
            self.assertIsNone(chunk.heading_path)
            self.assertIsNone(chunk.page_start)
            self.assertIsNone(chunk.page_end)

    def test_removes_nul_characters(self):
        document = DoclingDocument(name="nul")
        document.add_heading("Pay\x00roll")
        document.add_text(label=DocItemLabel.TEXT, text="Paid\x00 monthly.")

        chunk = chunking.chunk_document(document)[0]

        self.assertEqual(chunk.heading_path, ["Payroll"])
        self.assertEqual(chunk.text, "Paid monthly.")
        self.assertNotIn("\x00", chunk.embed_text)

    def test_document_without_text_fails(self):
        for text in (None, "   ", "\x00"):
            document = DoclingDocument(name="empty")
            if text is not None:
                document.add_text(label=DocItemLabel.TEXT, text=text)
            with self.assertRaisesRegex(chunking.NoTextError, "No text found in this file"):
                chunking.chunk_document(document)


if __name__ == "__main__":
    unittest.main()
