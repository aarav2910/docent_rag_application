"""No test here goes to the network: `get` is replaced."""

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from eval import config, dataset

ANSWERS = [f"a{n:03}" for n in range(396)]
OTHERS = [f"d{n:03}" for n in range(604)]
LISTS = {
    "pdf_urls": {paper: f"http://arxiv.org/pdf/{paper}" for paper in ANSWERS + OTHERS},
    "qrels": {f"q{n}": {"doc_id": ANSWERS[n % 396], "section_id": 0} for n in range(792)},
    "queries": {
        f"q{n}": {"query": "Q?", "type": "extractive", "source": "text" if n < 396 else "text-image"}
        for n in range(792)
    },
    "answers": {f"q{n}": f"A{n}" for n in range(792)},
}


class DatasetTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.asked, self.broken = [], set()
        for patcher in (
            patch.object(config, "METADATA", root / "dataset"),
            patch.object(config, "PDFS", root / "pdfs"),
            patch.object(config, "MANIFEST", root / "manifest.json"),
            patch.object(dataset, "get", self.get),
            patch.object(dataset, "WAIT_SECONDS", 0),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def get(self, url):
        self.asked.append(url)
        name = url.rsplit("/", 1)[1]
        if name.endswith(".json"):
            return json.dumps(LISTS[name[:-5]]).encode()
        return b"<html>slow down" if name in self.broken else b"%PDF-1.7"

    def run_quietly(self, no_pdfs=False):
        with redirect_stdout(io.StringIO()):
            return dataset.run(no_pdfs)

    def test_chooses_the_same_papers_and_all_their_questions(self):
        manifest = self.run_quietly()
        again = dataset.shuffled_papers(LISTS["qrels"], LISTS["pdf_urls"])

        self.assertEqual(manifest["answer_papers"], again[0][:100])
        self.assertEqual(manifest["distractor_papers"], again[1][:150])
        self.assertEqual(len(manifest["questions"]), 200)
        self.assertLessEqual(
            {q["doc_id"] for q in manifest["questions"]}, set(manifest["answer_papers"])
        )
        self.assertEqual(len(list(config.PDFS.glob("*.pdf"))), 250)

    def test_a_paper_that_fails_twice_is_replaced_by_the_next(self):
        answers, _ = dataset.shuffled_papers(LISTS["qrels"], LISTS["pdf_urls"])
        self.broken = {answers[0]}

        manifest = self.run_quietly()

        self.assertEqual(manifest["answer_papers"], answers[1:101])
        self.assertEqual(sum(url.endswith("/" + answers[0]) for url in self.asked), 2)

    def test_a_second_run_uses_the_manifest_and_downloads_nothing(self):
        first = self.run_quietly()
        self.asked.clear()

        self.assertEqual(self.run_quietly(), first)
        self.assertEqual(self.asked, [])

    def test_counts_without_downloading_any_pdf(self):
        manifest = self.run_quietly(no_pdfs=True)

        self.assertEqual(len(self.asked), 4)
        self.assertFalse(config.MANIFEST.exists())
        text = dataset.describe(manifest)
        self.assertIn("Papers: 250 (100 answer, 150 distractor)", text)
        self.assertIn("Questions: 200", text)

    def test_stops_when_every_download_fails(self):
        self.broken = set(ANSWERS + OTHERS)

        with self.assertRaisesRegex(dataset.DatasetError, "in a row"):
            self.run_quietly()

    def test_stops_if_the_dataset_has_other_counts(self):
        urls = {**LISTS["pdf_urls"], "extra": "http://arxiv.org/pdf/extra"}

        with self.assertRaisesRegex(dataset.DatasetError, "396 and 605"):
            dataset.shuffled_papers(LISTS["qrels"], urls)


if __name__ == "__main__":
    unittest.main()
