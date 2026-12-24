"""Runs the real SQL against a local Postgres."""

import unittest
import uuid

import numpy as np
import psycopg

from worker import db
from rag.chunking import Chunk
from worker.tests.local_db import LocalDatabaseTest, server_uri, setUpModule, tearDownModule  # noqa: F401

def vectors(count: int, size: int = 384) -> np.ndarray:
    return np.full((count, size), 0.5, dtype=np.float32)


def chunks(count: int) -> list[Chunk]:
    return [Chunk(n, f"text {n}", f"Heading\ntext {n}", ["Heading"], 1, 2) for n in range(count)]


class DatabaseTest(LocalDatabaseTest):
    def test_claims_the_oldest_document_once(self):
        newer = self.add("new.pdf", age=1)
        older = self.add("old.pdf", age=5)

        first, second, third = db.claim(), db.claim(), db.claim()

        self.assertEqual(first, {"id": older, "owner_id": self.owner,
                                 "file_name": "old.pdf", "attempts": 1})
        self.assertEqual(second["id"], newer)
        self.assertIsNone(third)
        status, attempts, _, lease, _, _ = self.row(older)
        self.assertEqual((status, attempts), ("processing", 1))
        self.assertIsNotNone(lease)

    def test_takes_over_an_expired_lease(self):
        self.add(status="processing", attempts=1, lease="now() + interval '5 minutes'")
        expired = self.add(status="processing", attempts=1, lease="now() - interval '1 minute'")

        self.assertEqual((db.claim()["id"], db.claim()), (expired, None))

    def test_closes_documents_that_crashed_three_times(self):
        crashed = self.add(status="processing", attempts=3, lease="now() - interval '1 minute'")

        self.assertIsNone(db.claim())

        status, _, error, lease, _, _ = self.row(crashed)
        self.assertEqual((status, error, lease), ("failed", db.CRASHED, None))

    def test_saves_chunks_and_marks_ready(self):
        document = self.add()
        doc = db.claim()

        self.assertTrue(db.save(doc, chunks(3), vectors(3), "model"))

        self.assertEqual(self.row(document), ("ready", 1, None, None, 3, "model"))
        saved = self.run_sql(
            "select owner_id, chunk_index, heading_path, page_start, page_end,"
            " search is not null from chunks order by chunk_index"
        )
        self.assertEqual(saved, [(self.owner, n, ["Heading"], 1, 2, True) for n in range(3)])

    def test_replaces_chunks_left_from_before(self):
        self.add()
        db.save(db.claim(), chunks(3), vectors(3), "model")
        self.run_sql("update documents set status = 'uploaded'")

        db.save(db.claim(), chunks(2), vectors(2), "model")

        self.assertEqual(self.chunk_count(), 2)

    def test_a_save_that_fails_halfway_leaves_no_chunks(self):
        document = self.add()
        doc = db.claim()
        mixed = [vectors(1)[0], vectors(1, size=3)[0]]

        with self.assertRaises(psycopg.Error):
            db.save(doc, chunks(2), mixed, "model")

        self.assertEqual(self.chunk_count(), 0)
        self.assertEqual(self.row(document)[0], "processing")

    def test_does_not_save_for_a_deleted_or_retaken_document(self):
        document = self.add()
        doc = db.claim()
        self.run_sql("update documents set attempts = 2")
        self.assertFalse(db.save(doc, chunks(1), vectors(1), "model"))
        self.assertIsNone(db.mark_failed(doc, "Nope", retry=False))
        self.assertEqual(self.row(document)[:3], ("processing", 2, None))

        self.run_sql("delete from documents")
        self.assertFalse(db.save(doc, chunks(1), vectors(1), "model"))
        self.assertIsNone(db.mark_failed(doc, "Nope", retry=True))
        self.assertEqual(self.chunk_count(), 0)

    def test_temporary_error_retries_then_fails_the_third_time(self):
        document = self.add()

        statuses = [db.mark_failed(db.claim(), "Try later.", retry=True) for _ in range(3)]

        self.assertEqual(statuses, ["uploaded", "uploaded", "failed"])
        self.assertEqual(self.row(document)[:4], ("failed", 3, "Try later.", None))
        self.assertIsNone(db.claim())

    def test_permanent_error_fails_at_once(self):
        document = self.add()

        self.assertEqual(db.mark_failed(db.claim(), "Bad file.", retry=False), "failed")

        self.assertEqual(self.row(document)[:3], ("failed", 1, "Bad file."))


if __name__ == "__main__":
    unittest.main()
