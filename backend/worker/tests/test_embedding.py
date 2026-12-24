import unittest
from unittest.mock import patch

import numpy as np

from rag import embedding


class EmbeddingTest(unittest.TestCase):
    def test_returns_normalised_vectors_of_the_column_size(self):
        vectors = embedding.embed(["Sick leave is ten days.", "Parking is behind the office."])

        self.assertEqual(vectors.shape, (2, embedding.DIMENSIONS))
        np.testing.assert_allclose(np.linalg.norm(vectors, axis=1), 1.0, rtol=1e-5)

    def test_keeps_the_order_across_batches(self):
        texts = [f"Rule number {n} about {'holidays ' * (n % 7)}" for n in range(70)]

        together = embedding.embed(texts)

        for n in (0, 33, 69):
            np.testing.assert_allclose(together[n], embedding.embed([texts[n]])[0], atol=1e-5)

    def test_related_texts_are_closer(self):
        leave, related, unrelated = embedding.embed(
            [
                "Employees get ten sick days per year.",
                "How much paid time off is there for illness?",
                "The server room is kept at 18 degrees.",
            ]
        )

        self.assertGreater(leave @ related, leave @ unrelated)

    def test_passes_the_batch_settings_to_the_model(self):
        with patch.object(embedding, "load_model") as load_model:
            embedding.embed(["a"])

        options = load_model.return_value.encode.call_args.kwargs
        self.assertEqual(options["batch_size"], 32)
        self.assertTrue(options["normalize_embeddings"])

    def test_loads_the_model_once(self):
        self.assertIs(embedding.load_model(), embedding.load_model())

    def test_no_texts_gives_no_vectors(self):
        self.assertEqual(embedding.embed([]).shape, (0, embedding.DIMENSIONS))


if __name__ == "__main__":
    unittest.main()
