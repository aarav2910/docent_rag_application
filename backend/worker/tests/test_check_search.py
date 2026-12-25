import unittest
from unittest.mock import patch

import numpy as np
from pydantic import SecretStr

from worker import check_search
from worker import db
from rag.chunking import Chunk
from worker.tests.local_db import LocalDatabaseTest, setUpModule, tearDownModule  # noqa: F401


def direction(*weights: float) -> np.ndarray:
    vector = np.zeros(384, dtype=np.float32)
    vector[: len(weights)] = weights
    return vector / np.linalg.norm(vector)


class SearchTest(LocalDatabaseTest):
    def store(self, weights):
        document = self.add()
        chunks = [
            Chunk(n, f"text {n}", f"text {n}", None, None, None) for n in range(len(weights))
        ]
        db.save(db.claim(), chunks, [direction(*w) for w in weights], "model")
        return document

    def search(self, document):
        key = SecretStr("sk-test-key")
        fake = patch.object(check_search, "embed_question", return_value=list(direction(1)))
        with fake as embed, patch.object(db, "openai_api_key", return_value=key):
            results = check_search.search(document, "Sick days?")
        embed.assert_called_once_with("Sick days?", key)
        return results

    def test_returns_the_five_closest_chunks_of_that_document_only(self):
        document = self.store([(1, n) for n in (6, 0, 3, 1, 5, 2, 4)])
        self.store([(1,)])

        results = self.search(document)

        self.assertEqual([r["text"] for r in results], [f"text {n}" for n in (1, 3, 5, 2, 6)])
        self.assertAlmostEqual(results[0]["score"], 1.0, places=5)

    def test_describes_heading_and_pages(self):
        base = {"score": 0.5, "heading_path": ["A", "B"], "page_start": 2, "page_end": 3}
        self.assertEqual(check_search.describe(base), "score 0.500 | A > B | pages 2-3")
        empty = {**base, "heading_path": None, "page_start": None, "page_end": None}
        self.assertEqual(
            check_search.describe(empty), "score 0.500 | no heading | no page numbers"
        )


if __name__ == "__main__":
    unittest.main()
