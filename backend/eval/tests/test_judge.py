"""The judge, with DeepEval's metrics replaced. No call is made."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from eval import judge, rejudge, report, run


def metric(score=None, cost=0.001, error=None):
    fake = MagicMock(score=score, evaluation_cost=cost, reason="because")
    fake.measure.side_effect = error
    return fake


class JudgeTest(unittest.TestCase):
    def judged(self, correctness, recall, chunks=("chunk",)):
        with (
            patch.object(judge, "GEval", return_value=correctness) as geval,
            patch.object(judge, "ContextualRecallMetric", return_value=recall) as contextual,
            redirect_stdout(io.StringIO()),
        ):
            result = judge.judge(None, "Q?", "expected", "answer", list(chunks))
        return result, geval, contextual

    def test_uses_fixed_steps_and_adds_up_the_cost(self):
        result, geval, contextual = self.judged(metric(0.8), metric(1.0))

        self.assertEqual((result["correctness"], result["context_recall"]), (0.8, 1.0))
        self.assertAlmostEqual(result["judge_cost"], 0.002)
        self.assertEqual(geval.call_args.kwargs["evaluation_steps"], judge.CORRECTNESS_STEPS)
        self.assertNotIn("criteria", geval.call_args.kwargs)
        self.assertFalse(contextual.call_args.kwargs["include_reason"])

    def test_a_failed_call_leaves_the_score_empty(self):
        result, _, _ = self.judged(metric(error=RuntimeError()), metric(0.5))

        self.assertEqual((result["correctness"], result["context_recall"]), (None, 0.5))

    def test_no_chunks_means_no_recall_call(self):
        result, _, contextual = self.judged(metric(0.0), metric(), chunks=())

        self.assertEqual(result["context_recall"], 0.0)
        contextual.assert_not_called()

    def test_only_recall_is_told_the_question(self):
        correctness, recall = metric(1.0), metric(1.0)

        self.judged(correctness, recall)

        self.assertEqual(correctness.measure.call_args.args[0].expected_output, "expected")
        self.assertEqual(
            recall.measure.call_args.args[0].expected_output,
            'The answer to the question "Q?" is: expected',
        )

    def test_rejudging_keeps_the_old_score_and_the_rest(self):
        row = {"query": "Q?", "expected": "Yes.", "answer": "Yes.", "chunks": ["c"],
               "context_recall": 0.0, "correctness": 1.0}
        with tempfile.TemporaryDirectory() as folder:
            output = Path(folder) / "out.json"
            with (
                patch.object(rejudge, "judge_recall", return_value=(1.0, 0.001)),
                redirect_stdout(io.StringIO()),
            ):
                rejudge.rejudge(None, [row], output)
            saved = json.loads(output.read_text())[0]

        self.assertEqual((saved["context_recall_old"], saved["context_recall"]), (0.0, 1.0))
        self.assertEqual((saved["correctness"], saved["answer"]), (1.0, "Yes."))

    def test_resuming_skips_what_is_already_answered(self):
        questions = [{"id": "a"}, {"id": "b"}]

        self.assertEqual(run.not_done(questions, [{"id": "a"}]), [{"id": "b"}])

    def test_right_paper_and_averages(self):
        self.assertEqual(run.right_paper("a", ["b", "a"]), 1)
        self.assertEqual(run.right_paper("a", ["b"]), 0)
        results = [{"correctness": 1.0}, {"correctness": None}, {"correctness": 0.0}]
        self.assertEqual(report.scores(results)["correctness"], 0.5)


if __name__ == "__main__":
    unittest.main()
