"""The whole flow, with a local database and a fake storage download."""

import io
import tempfile
import threading
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
from pydantic import SecretStr

from worker import db
from worker import ingest
from worker import storage
from worker.tests.local_db import LocalDatabaseTest, setUpModule, tearDownModule  # noqa: F401


class IngestTest(LocalDatabaseTest):
    def setUp(self):
        super().setUp()
        self.files = {}  # document id -> bytes, or the error the download raises
        self.folders = []
        fake_embed = lambda texts, key: np.full((len(texts), 384), 0.5, dtype=np.float32)
        for patcher in (
            patch.object(storage, "download_document", self.download),
            patch.object(ingest, "embed", fake_embed),
            patch.object(db, "openai_api_key", return_value=SecretStr("sk-test-key")),
            patch.object(ingest, "POLL_SECONDS", 0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def download(self, doc, folder):
        self.folders.append(folder)
        content = self.files[doc["id"]]
        if isinstance(content, Exception):
            raise content
        path = folder / f"{doc['id']}.{doc['file_name'].rsplit('.', 1)[1]}"
        path.write_bytes(content)
        return path

    def upload(self, file_name, content, **options):
        document_id = self.add(file_name, **options)
        self.files[str(document_id)] = content
        return document_id

    def run_once(self):
        output = io.StringIO()
        with redirect_stdout(output), self.assertLogs("ingest") as logs:
            ingest.log.error("start")  # assertLogs needs at least one line
            self.assertEqual(ingest.run(once=True, stop=threading.Event()), 0)
        self.logged = "\n".join(logs.output)
        return output.getvalue().splitlines()

    def test_a_text_file_ends_ready_and_the_folder_is_deleted(self):
        document = self.upload("notes.txt", b"Sick leave is ten days.")

        lines = self.run_once()

        self.assertEqual(self.row(document)[0], "ready")
        self.assertEqual(self.chunk_count(), 1)
        self.assertEqual(self.row(document)[5], "text-embedding-3-small")
        self.assertRegex(lines[0], r"^notes\.txt \| 1 chunks \| [\d.]+s \| ready$")
        self.assertFalse(self.folders[0].exists())

    def test_the_file_name_is_searched_but_not_shown(self):
        self.upload("Staff handbook v2.1.txt", b"Sick leave is ten days.")
        self.upload("x" * 150 + ".txt", b"Other text.")

        self.run_once()

        rows = dict(self.run_sql("select text, embed_text from chunks"))
        self.assertEqual(
            rows["Sick leave is ten days."], "Staff handbook v2.1\nSick leave is ten days."
        )
        self.assertEqual(rows["Other text."], "x" * 100 + "\nOther text.")
        found = self.run_sql(
            "select text from chunks where search @@ to_tsquery('english', 'handbook')"
        )
        self.assertEqual(found, [("Sick leave is ten days.",)])

    def test_bad_files_fail_at_once_with_a_clear_message(self):
        cases = {
            self.upload("empty.txt", b""): "This file is empty.",
            self.upload("blank.txt", b"  \n\n "): "No text found in this file.",
            self.upload("broken.pdf", b"nope"): "This file is damaged and could not be opened.",
            self.upload("latin.txt", b"caf\xe9"): "This text file is not saved as UTF-8.",
            self.upload("a.exe", b"x"): "This file type is not supported.",
            self.upload("broken.docx", b"nope"):
                "This file is damaged, password-protected or unsupported.",
        }

        self.run_once()

        for document, message in cases.items():
            self.assertEqual(self.row(document)[:3], ("failed", 1, message))
        self.assertFalse(any(folder.exists() for folder in self.folders))

    def test_a_temporary_error_retries_and_fails_the_third_time(self):
        document = self.upload("a.txt", ConnectionError("network down"))

        lines = self.run_once()

        self.assertEqual([line.split(" | ")[-1] for line in lines][:2], ["will retry"] * 2)
        self.assertEqual(self.row(document)[:2], ("failed", 3))
        self.assertIn("network down", self.logged)
        self.assertFalse(any(folder.exists() for folder in self.folders))

    def test_one_failure_does_not_stop_the_others(self):
        self.upload("bad.pdf", b"nope", age=5)
        good = self.upload("good.txt", b"Still processed.")

        self.run_once()

        self.assertEqual(self.row(good)[0], "ready")

    def test_a_document_deleted_during_processing_is_skipped(self):
        self.upload("a.txt", b"Some text.")
        with patch.object(ingest, "embed") as embed:
            def delete_then_embed(texts, key):
                self.run_sql("delete from documents")
                return np.full((len(texts), 384), 0.5, dtype=np.float32)

            embed.side_effect = delete_then_embed
            lines = self.run_once()

        self.assertIn("skipped", lines[0])
        self.assertEqual(self.chunk_count(), 0)

    def test_the_log_leaves_out_document_text(self):
        document = self.upload("a.txt", b"Some text.")
        error = ValueError("insert failed\nDETAIL: Failing row contains (SECRET TEXT)")
        with patch.object(db, "save", side_effect=error):
            self.run_once()

        self.assertNotIn("SECRET TEXT", self.logged)
        self.assertEqual(
            self.row(document)[2], "Something went wrong while processing this file."
        )

    def test_removes_only_its_own_leftover_folders(self):
        with tempfile.TemporaryDirectory() as root:
            leftover = Path(root) / f"{ingest.TEMP_PREFIX}abc"
            other = Path(root) / "someone-else"
            for folder in (leftover, other):
                folder.mkdir()
                (folder / "file.pdf").write_bytes(b"x")

            with patch.object(tempfile, "gettempdir", return_value=root):
                ingest.remove_leftovers()

            self.assertEqual(list(Path(root).iterdir()), [other])

    def test_stops_when_asked(self):
        document = self.upload("a.txt", b"Some text.")
        stop = threading.Event()
        stop.set()

        ingest.run(once=False, stop=stop)

        self.assertEqual(self.row(document)[0], "uploaded")


if __name__ == "__main__":
    unittest.main()
