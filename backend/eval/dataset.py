"""Choose the papers and questions, and download the PDFs.

    python -m eval.dataset            choose, download and write data/manifest.json
    python -m eval.dataset --no-pdfs  only fetch the dataset's lists and show counts

The dataset is vectara/open_ragbench (CC-BY-NC-4.0). The PDFs come from arXiv.
"""

import argparse
import json
import random
import re
import sys
import time
import urllib.request
from collections import Counter
from pathlib import Path

from eval import config

BASE_URL = "https://huggingface.co/datasets/vectara/open_ragbench/resolve/main/pdf/arxiv/"
FILES = ("queries.json", "answers.json", "qrels.json", "pdf_urls.json")
# What the dataset holds (its card rounds this to 400 and 600), and how many to use
ALL_ANSWER_PAPERS, ALL_DISTRACTORS = 396, 604
ANSWER_PAPERS, DISTRACTORS = 100, 150

WAIT_SECONDS = 3  # between requests, as arXiv asks
TIMEOUT_SECONDS = 60
ATTEMPTS = 2
# This many papers failing in a row means the network is down, not the papers
MAX_FAILED_IN_A_ROW = 5
# A paper id becomes a file name, and it comes from a downloaded file
PAPER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")


class DatasetError(RuntimeError):
    """Stops the run with a message."""


def get(url: str) -> bytes:
    request = urllib.request.Request(url, headers={"User-Agent": "rag-eval"})
    with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
        return response.read()


def save(path: Path, data: bytes) -> None:
    """A stopped run never leaves half a file, which would be taken as done."""
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    part.write_bytes(data)
    part.replace(path)


def load_metadata() -> dict[str, dict]:
    """The four lists, by name without ".json". Downloaded once."""
    lists = {}
    for name in FILES:
        path = config.METADATA / name
        if not path.exists():
            print(f"Downloading {name}")
            save(path, get(BASE_URL + name))
        lists[path.stem] = json.loads(path.read_text(encoding="utf-8"))
    return lists


def shuffled_papers(qrels: dict, pdf_urls: dict) -> tuple[list[str], list[str]]:
    """All answer papers and all distractors, each in the order they are taken."""
    answers = {entry["doc_id"] for entry in qrels.values()}
    distractors = set(pdf_urls) - answers
    counts = (len(answers), len(distractors))
    if counts != (ALL_ANSWER_PAPERS, ALL_DISTRACTORS) or not answers <= set(pdf_urls):
        raise DatasetError(
            f"Expected {ALL_ANSWER_PAPERS} answer papers and {ALL_DISTRACTORS} distractors,"
            f" all with a PDF address, but found {counts[0]} and {counts[1]}."
        )
    bad = [paper for paper in pdf_urls if not PAPER_ID.fullmatch(paper)]
    if bad:
        raise DatasetError(f"Unexpected paper id: {bad[0]!r}")
    rng = random.Random(config.SEED)
    answers, distractors = sorted(answers), sorted(distractors)
    rng.shuffle(answers)
    rng.shuffle(distractors)
    return answers, distractors


def pdf_path(paper: str) -> Path:
    return config.PDFS / f"{paper}.pdf"


def download_pdf(paper: str, url: str) -> bool:
    """True once the PDF is on disk. Tries twice."""
    path = pdf_path(paper)
    if path.exists():
        return True
    url = url.replace("http://", "https://", 1)
    if not url.startswith("https://arxiv.org/"):
        print(f"{paper}: not an arXiv address, skipped")
        return False
    for _ in range(ATTEMPTS):
        time.sleep(WAIT_SECONDS)
        try:
            data = get(url)
            if not data.startswith(b"%PDF"):
                raise ValueError("not a PDF")
            save(path, data)
            return True
        except Exception as error:
            print(f"{paper}: {type(error).__name__}: {error}")
    return False


def take(order: list[str], count: int, fetch) -> list[str]:
    """The first `count` papers of `order` that `fetch` manages to get."""
    chosen, failed_in_a_row = [], 0
    for paper in order:
        if len(chosen) == count:
            break
        if fetch(paper):
            chosen.append(paper)
            failed_in_a_row = 0
            print(f"{len(chosen)}/{count} {paper}")
        else:
            failed_in_a_row += 1
            if failed_in_a_row == MAX_FAILED_IN_A_ROW:
                raise DatasetError(
                    f"{MAX_FAILED_IN_A_ROW} papers failed in a row. Check the connection"
                    " and run again; files already downloaded are kept."
                )
    if len(chosen) < count:
        raise DatasetError(f"Only {len(chosen)} of {count} papers could be downloaded.")
    return chosen


def build_manifest(lists: dict, answers: list[str], distractors: list[str]) -> dict:
    """What every run uses: the papers, and every question about the answer papers."""
    chosen = set(answers)
    questions = [
        {
            "id": key,
            "query": lists["queries"][key]["query"],
            "type": lists["queries"][key]["type"],
            "source": lists["queries"][key]["source"],
            "answer": lists["answers"][key],
            "doc_id": found["doc_id"],
            "section_id": found["section_id"],
        }
        for key, found in sorted(lists["qrels"].items())
        if found["doc_id"] in chosen
    ]
    urls = {paper: lists["pdf_urls"][paper] for paper in answers + distractors}
    return {
        "seed": config.SEED,
        "answer_papers": answers,
        "distractor_papers": distractors,
        "pdf_urls": urls,
        "questions": questions,
    }


def describe(manifest: dict) -> str:
    """The numbers of papers and questions, by the question's source type."""
    answers = len(manifest["answer_papers"])
    distractors = len(manifest["distractor_papers"])
    questions = manifest["questions"]
    by_source = Counter(q["source"] for q in questions)
    papers = Counter(source for source, _ in {(q["source"], q["doc_id"]) for q in questions})
    lines = [
        f"Papers: {answers + distractors} ({answers} answer, {distractors} distractor)",
        f"Questions: {len(questions)}",
        "",
        f"{'source':<18}{'questions':>10}{'answer papers':>15}",
        *(f"{source:<18}{by_source[source]:>10}{papers[source]:>15}" for source in sorted(by_source)),
        "A paper with questions of several types is counted under each.",
    ]
    return "\n".join(lines)


def run(no_pdfs: bool) -> dict:
    """The manifest. Once it is written, its choice of papers never changes."""
    if config.MANIFEST.exists():
        manifest = json.loads(config.MANIFEST.read_text(encoding="utf-8"))
        if not no_pdfs:
            missing = [p for p, url in manifest["pdf_urls"].items() if not download_pdf(p, url)]
            if missing:
                raise DatasetError(f"Could not download: {', '.join(missing)}. Run again.")
        return manifest
    lists = load_metadata()
    answers, distractors = shuffled_papers(lists["qrels"], lists["pdf_urls"])
    if no_pdfs:
        # Not saved: a paper that fails to download is replaced by the next one
        return build_manifest(lists, answers[:ANSWER_PAPERS], distractors[:DISTRACTORS])

    def fetch(paper):
        return download_pdf(paper, lists["pdf_urls"][paper])

    answers = take(answers, ANSWER_PAPERS, fetch)
    manifest = build_manifest(lists, answers, take(distractors, DISTRACTORS, fetch))
    save(config.MANIFEST, json.dumps(manifest, indent=1).encode())
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--no-pdfs", action="store_true", help="only show the counts")
    args = parser.parse_args()
    try:
        manifest = run(args.no_pdfs)
    except (DatasetError, OSError) as error:
        print(error, file=sys.stderr)
        return 1
    print(describe(manifest))
    return 0


if __name__ == "__main__":
    sys.exit(main())
