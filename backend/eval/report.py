"""Write a run's results.csv, summary.json and its line in results/summary.csv.

    python -m eval.report eval/data/run_baseline.json --name baseline

makes them from answers already saved, without any call to OpenAI.
"""

import argparse
import csv
import json
import math
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

from eval import config
from rag.answer import CANDIDATES, SOURCES
from rag.simple_chunking import MAX_CHARS, OVERLAP_CHARS

COLUMNS = (
    "id", "source", "question", "expected_answer", "answer", "expected_paper",
    "papers_found", "correctness", "correctness_reason", "context_recall", "right_paper",
    "search_seconds", "llm_seconds", "total_seconds", "tokens_in", "tokens_out",
    "rag_cost", "judge_cost", "error",
)
SCORES = ("correctness", "context_recall", "right_paper")


def judge_cost(row: dict) -> float:
    """All that judging this row cost, a second look at recall included."""
    return row.get("judge_cost", 0) + row.get("rejudge_cost", 0)


def csv_row(row: dict) -> dict:
    renamed = {
        "question": row["query"],
        "expected_answer": row["expected"],
        "expected_paper": row["doc_id"],
        "papers_found": " ".join(row.get("papers_found", [])),
        "judge_cost": judge_cost(row),
    }
    return {column: {**row, **renamed}.get(column) for column in COLUMNS}


def mean(values: list) -> float | None:
    """Of the values there are."""
    values = [value for value in values if value is not None]
    return round(sum(values) / len(values), 4) if values else None


def scores(rows: list[dict]) -> dict:
    """A failed answer is 0 for correctness. A failed judge call is left out."""
    return {name: mean([row.get(name) for row in rows]) for name in SCORES}


def latency(rows: list[dict]) -> dict:
    times = sorted(row["total_seconds"] for row in rows if not row.get("error"))
    if not times:
        return {"average": None, "median": None, "p95": None}
    return {
        "average": round(statistics.mean(times), 3),
        "median": round(statistics.median(times), 3),
        "p95": round(times[math.ceil(0.95 * len(times)) - 1], 3),  # nearest rank
    }


def summarise(rows: list[dict]) -> dict:
    answered = [row for row in rows if not row.get("error")]
    rag = sum(row.get("rag_cost", 0) for row in rows)
    judging = sum(judge_cost(row) for row in rows)
    judged = [row for row in answered if "correctness" in row]
    return {
        "questions": len(rows),
        "failures": [row["id"] for row in rows if row.get("error")],
        "judge_failures": sum(
            row["correctness"] is None or row["context_recall"] is None for row in judged
        ),
        "scores": scores(rows),
        "latency_seconds": latency(rows),
        "cost": {
            "rag_total": round(rag, 5),
            "rag_per_question": round(rag / len(answered), 6) if answered else None,
            "judge_total": round(judging, 5),
            "judge_per_question": round(judging / len(judged), 6) if judged else None,
        },
        "by_source": {
            source: {"questions": len(group), **scores(group)}
            for source in sorted({row["source"] for row in rows})
            for group in [[row for row in rows if row["source"] == source]]
        },
    }


def git(*command: str) -> str:
    done = subprocess.run(["git", *command], cwd=config.HERE, capture_output=True, text=True)
    return done.stdout.strip()


def settings() -> dict:
    return {
        "chat_model": config.CHAT_MODEL,
        "judge_model": config.JUDGE_MODEL,
        "embedding_model": config.EMBEDDING_MODEL,
        "chunks_to_llm": SOURCES,
        "search_candidates": CANDIDATES,
        "chunk_max_chars": MAX_CHARS,
        "chunk_overlap_chars": OVERLAP_CHARS,
        "question_sources": list(config.QUESTION_SOURCES),
        "seed": config.SEED,
        "git_commit": git("rev-parse", "--short", "HEAD"),
        # The commit alone does not describe the code if something was edited
        "uncommitted_changes": bool(git("status", "--porcelain", "--", "..")),
    }


def run_folder(name: str, resume: bool) -> Path:
    """results/<date-time>_<name>, or the latest one of that name to go on with."""
    if resume:
        stamp = "[0-9]" * 4 + "-[0-9][0-9]-[0-9][0-9]_" + "[0-9]" * 6
        earlier = sorted(config.RESULTS.glob(f"{stamp}_{name}"))
        if earlier:
            return earlier[-1]
    folder = config.RESULTS / f"{datetime.now():%Y-%m-%d_%H%M%S}_{name}"
    folder.mkdir(parents=True)
    return folder


def write_rows(folder: Path, rows: list[dict]) -> None:
    with open(folder / "results.csv", "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, COLUMNS)
        writer.writeheader()
        writer.writerows(csv_row(row) for row in rows)


def add_to_overview(folder: Path, name: str, summary: dict) -> None:
    """One line per run. A resumed run replaces its own line."""
    path = config.RESULTS / "summary.csv"
    lines = []
    if path.exists():
        with open(path, newline="", encoding="utf-8") as file:
            lines = [line for line in csv.DictReader(file) if line["folder"] != folder.name]
    used, cost = summary["settings"], summary["cost"]
    lines.append(
        {
            "folder": folder.name,
            "name": name,
            "git_commit": used["git_commit"],
            "chat_model": used["chat_model"],
            "chunks_to_llm": used["chunks_to_llm"],
            "questions": summary["questions"],
            "failures": len(summary["failures"]),
            **summary["scores"],
            "median_seconds": summary["latency_seconds"]["median"],
            "p95_seconds": summary["latency_seconds"]["p95"],
            "rag_cost": cost["rag_total"],
            "judge_cost": cost["judge_total"],
        }
    )
    with open(path, "w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, lines[-1].keys(), extrasaction="ignore")
        writer.writeheader()
        writer.writerows(lines)


def write_summary(folder: Path, name: str, rows: list[dict], **extra) -> dict:
    summary = {"name": name, **summarise(rows), "settings": settings(), **extra}
    (folder / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    add_to_overview(folder, name, summary)
    return summary


def describe(summary: dict) -> str:
    cost, seconds = summary["cost"], summary["latency_seconds"]
    return "\n".join(
        [
            f"{summary['questions']} questions, {len(summary['failures'])} failed,"
            f" {summary['judge_failures']} judge failures",
            *(f"{name}: {value}" for name, value in summary["scores"].items()),
            f"seconds: average {seconds['average']}, median {seconds['median']},"
            f" 95th percentile {seconds['p95']}",
            f"RAG cost: ${cost['rag_total']:.4f}, judge cost: ${cost['judge_total']:.4f}",
        ]
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("saved", type=Path, help="answers of a run, data/run_<name>.json")
    parser.add_argument("--name", required=True)
    args = parser.parse_args()
    rows = json.loads(args.saved.read_text(encoding="utf-8"))
    folder = run_folder(args.name, resume=False)
    write_rows(folder, rows)
    # The settings are those of today, not necessarily of when the run was made
    summary = write_summary(folder, args.name, rows, made_from=args.saved.name)
    print(describe(summary))
    print(f"Saved in {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
