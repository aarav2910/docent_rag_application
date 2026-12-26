"""The averages, the files and a run that fails part way. No call is made."""

import csv
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import MagicMock, patch

from eval import config, report, run


def row(number, **changes):
    return {
        "id": f"q{number}", "source": "text", "query": "Q?", "expected": "Yes.",
        "answer": "Yes,\nit is.", "doc_id": "p1", "papers_found": ["p1", "p2"],
        "correctness": 1.0, "context_recall": 1.0, "right_paper": 1,
        "total_seconds": float(number), "rag_cost": 0.001, "judge_cost": 0.002, **changes,
    }


ROWS = [
    row(1),
    row(2, correctness=None, rejudge_cost=0.004),  # the judge failed
    {"id": "q3", "source": "text", "query": "Q?", "expected": "No.", "doc_id": "p1",
     "answer": "", "correctness": 0.0, "error": "AIError"},
]


class ReportTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        patcher = patch.object(config, "RESULTS", self.root / "results")
        patcher.start()
        self.addCleanup(patcher.stop)

    def read(self, path):
        with open(path, newline="", encoding="utf-8") as file:
            return list(csv.DictReader(file))

    def test_averages_latency_and_cost(self):
        summary = report.summarise(ROWS)

        self.assertEqual(summary["scores"]["correctness"], 0.5)  # 1 and the failure's 0
        self.assertEqual(summary["scores"]["context_recall"], 1.0)
        self.assertEqual((summary["failures"], summary["judge_failures"]), (["q3"], 1))
        self.assertEqual(summary["latency_seconds"], {"average": 1.5, "median": 1.5, "p95": 2.0})
        self.assertEqual(summary["cost"]["rag_total"], 0.002)
        self.assertEqual(summary["cost"]["judge_total"], 0.008)
        self.assertEqual(summary["by_source"]["text"]["questions"], 3)

    def test_writes_the_files_and_one_line_for_each_run(self):
        folder = report.run_folder("a", resume=False)
        report.write_rows(folder, ROWS)
        report.write_summary(folder, "a", ROWS[:1])
        self.assertEqual(report.run_folder("a", resume=True), folder)
        report.write_summary(folder, "a", ROWS)

        saved = self.read(folder / "results.csv")
        self.assertEqual([r["id"] for r in saved], ["q1", "q2", "q3"])
        self.assertEqual(saved[0]["answer"], "Yes,\nit is.")
        self.assertEqual((saved[0]["papers_found"], saved[2]["error"]), ("p1 p2", "AIError"))
        overview = self.read(config.RESULTS / "summary.csv")
        self.assertEqual([(r["name"], r["questions"]) for r in overview], [("a", "3")])
        self.assertEqual(json.loads((folder / "summary.json").read_text())["settings"]["seed"], 42)

    def main(self, *arguments):
        with (
            patch("sys.argv", ["run", *arguments]),
            redirect_stdout(io.StringIO()) as out,
            redirect_stderr(io.StringIO()),
        ):
            return run.main(), out.getvalue()

    def run_patches(self, answer):
        questions = [
            {"id": f"q{n}", "source": "text", "query": "Q?", "answer": "A", "doc_id": "p1"}
            for n in range(3)
        ]
        manifest = self.root / "manifest.json"
        manifest.write_text(json.dumps({"questions": questions}))
        for patcher in (
            patch.object(config, "DATA", self.root),
            patch.object(config, "MANIFEST", manifest),
            patch.object(run.database, "openai_api_key", MagicMock()),
            patch.object(run.database, "start", MagicMock()),
            patch.object(run, "LocalClient", MagicMock()),
            patch.object(run, "answer", answer),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_resume_tries_only_failed_and_missing_questions(self):
        good = {"answer": "A", "chunks": [], "papers_found": ["p1"], "search_seconds": 0.1,
                "llm_seconds": 0.1, "total_seconds": 0.2, "tokens_in": 1, "tokens_out": 1,
                "rag_cost": 0.001}
        answer = MagicMock(side_effect=[dict(good), RuntimeError(), dict(good)])
        self.run_patches(answer)

        self.assertEqual(self.main("--name", "a", "--no-judge")[0], 1)
        self.assertEqual(self.main("--name", "a", "--no-judge")[0], 1)  # needs --resume
        answer.side_effect = [dict(good)]
        self.assertEqual(self.main("--name", "a", "--no-judge", "--resume")[0], 0)

        self.assertEqual(answer.call_count, 4)
        (folder,) = [p for p in config.RESULTS.iterdir() if p.is_dir()]
        saved = self.read(folder / "results.csv")
        self.assertEqual(sorted(r["id"] for r in saved), ["q0", "q1", "q2"])
        self.assertEqual({r["error"] for r in saved}, {""})

    def test_all_shows_the_cost_and_waits_for_a_yes(self):
        answer = MagicMock()
        self.run_patches(answer)

        with patch("builtins.input", return_value="n"):
            _, output = self.main("--name", "a", "--all")

        self.assertIn("Expected cost: about $0.00", output)
        answer.assert_not_called()
        self.assertFalse(config.RESULTS.exists())


if __name__ == "__main__":
    unittest.main()
