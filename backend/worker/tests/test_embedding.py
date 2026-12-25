import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import httpx
import numpy as np
import openai
from pydantic import SecretStr

from rag import embedding
from rag.llm import AIBusy, AIError

KEY = SecretStr("sk-test-key")


def answer(**options):
    """Each text "n" gets a vector starting with n, listed in reverse order."""
    data = [
        SimpleNamespace(index=index, embedding=[float(text)] + [0.0] * 383)
        for index, text in enumerate(options["input"])
    ]
    return SimpleNamespace(data=data[::-1])


class EmbeddingTest(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.create = self.client.embeddings.create
        self.create.side_effect = answer
        patcher = patch.object(embedding.openai, "OpenAI", return_value=self.client)
        self.made = patcher.start()
        self.addCleanup(patcher.stop)

    def test_sends_batches_and_keeps_the_order(self):
        texts = [str(n) for n in range(250)]

        vectors = embedding.embed(texts, KEY)

        self.assertEqual(vectors.shape, (250, 384))
        np.testing.assert_array_equal(vectors[:, 0], range(250))
        self.assertEqual(
            [len(call.kwargs["input"]) for call in self.create.call_args_list], [100, 100, 50]
        )
        self.assertEqual(self.create.call_args.kwargs["model"], "text-embedding-3-small")
        self.assertEqual(self.create.call_args.kwargs["dimensions"], 384)

    def test_chunks_are_retried_and_questions_are_not(self):
        embedding.embed(["1"], KEY)
        chunk_options = self.made.call_args.kwargs
        embedding.embed_question("1", KEY)
        question_options = self.made.call_args.kwargs

        self.assertEqual((chunk_options["max_retries"], chunk_options["timeout"]), (5, 60))
        self.assertEqual((question_options["max_retries"], question_options["timeout"]), (0, 10))
        self.assertEqual(chunk_options["api_key"], "sk-test-key")

    def test_failures_become_ai_errors_without_the_message(self):
        response = httpx.Response(429, request=httpx.Request("POST", "https://llm.test"))
        busy = openai.RateLimitError("slow down", response=response, body=None)
        for failure, expected in ((busy, AIBusy), (RuntimeError("private text"), AIError)):
            self.create.side_effect = failure
            with self.assertLogs("rag") as logs, self.assertRaises(expected):
                embedding.embed(["1"], KEY)
            self.assertNotIn("private text", "".join(logs.output))

    def test_a_missing_vector_is_an_error(self):
        self.create.side_effect = lambda **options: SimpleNamespace(data=[])

        with self.assertLogs("rag"), self.assertRaises(AIError):
            embedding.embed(["1"], KEY)

    def test_no_texts_makes_no_call(self):
        self.assertEqual(embedding.embed([], KEY).shape, (0, embedding.DIMENSIONS))
        self.made.assert_not_called()


if __name__ == "__main__":
    unittest.main()
