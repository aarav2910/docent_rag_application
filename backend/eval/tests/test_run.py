"""Answering, with a throwaway database and no call to OpenAI."""

import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import openai
import httpx
import pgserver
from pydantic import SecretStr

from eval import config, database, load, run
from eval.local_client import LocalClient
from rag import answer
from rag.simple_chunking import Chunk

KEY = SecretStr("sk-test")


def busy():
    response = httpx.Response(429, request=httpx.Request("POST", "https://llm.test"))
    return openai.RateLimitError("slow down", response=response, body=None)


def completion(text):
    return SimpleNamespace(
        choices=[SimpleNamespace(message=SimpleNamespace(content=text))],
        usage=SimpleNamespace(prompt_tokens=1000, completion_tokens=100),
    )


class AnswerTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / "db"
        self.addCleanup(lambda: path.exists() and pgserver.get_server(path).cleanup())
        for patcher in (
            patch.object(config, "DATABASE", path),
            patch.object(answer, "embed_question", lambda text, key: [0.5] * 384),
            patch.object(run, "BUSY_WAIT_SECONDS", 0),
            patch.dict("os.environ"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        uri = database.start()
        database.create_session()
        chunk = Chunk(0, "Sick leave is ten days.", "Sick leave is ten days.", None, 2, 2)
        load.store("2401.00001v2", [chunk], np.full((1, 384), 0.5, np.float32))
        self.client = LocalClient(uri)
        self.addCleanup(self.client.close)

    def test_answers_with_the_apps_code_after_a_rate_limit(self):
        replies = [busy(), completion("Ten days [S1].")]
        with patch.object(run, "request_completion", side_effect=replies) as request:
            result = run.answer(self.client, "How long is sick leave?", KEY)

        model, messages = request.call_args.args
        self.assertEqual(model.llm_model, config.CHAT_MODEL)
        self.assertIn("Sick leave is ten days.", messages[-1]["content"])
        self.assertEqual(len(messages), 2)  # no history
        self.assertEqual(result["answer"], "Ten days.")
        self.assertEqual(result["papers_found"], ["2401.00001v2"])
        self.assertEqual((result["tokens_in"], result["tokens_out"]), (1000, 100))

    def test_costs_the_question_and_the_answer(self):
        with patch.object(run, "count_tokens", return_value=1000):
            cost = run.rag_cost("Q?", 1_000_000, 1_000_000)

        self.assertAlmostEqual(cost, 0.40 + 1.60 + 0.00002)

    def test_the_50_questions_are_always_the_same(self):
        questions = [{"id": f"q{n:03}", "source": "text"} for n in range(200)]
        others = [{"id": f"x{n}", "source": "text-image"} for n in range(10)]

        first = run.choose(questions + others, False)

        self.assertEqual(len(first), 50)
        self.assertEqual(run.choose(questions[::-1], False), first)
        self.assertEqual(len(run.choose(questions + others, True)), 200)  # text only
        self.assertEqual(run.choose(questions, False, 120)[:50], first)
        self.assertEqual(len({q["id"] for q in run.choose(questions, False, 120)}), 120)


if __name__ == "__main__":
    unittest.main()
