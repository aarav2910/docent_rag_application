"""Answer questions with the app's RAG, one at a time, and judge the answers.

    python -m eval.run --name baseline --limit 5   the first 5 of the 50 questions
    python -m eval.run --name baseline             the 50 questions
    python -m eval.run --name baseline --limit 200 those 50 and 150 more
    python -m eval.run --name baseline --all       every question, after showing the cost
    python -m eval.run --name baseline --resume    go on with a stopped run

Give --resume the same --all or --limit as before. --no-judge skips the judge.
Results are written to results/<date-time>_<name>/ after each question.
"""

import argparse
import json
import logging
import random
import re
import sys
import time
from pathlib import Path

import openai

from eval import config, database
from eval.judge import judge, judge_model
from eval.load import agreed, count_tokens
from eval.local_client import LocalClient
from eval.report import describe, run_folder, write_rows, write_summary
from rag.answer import NOTHING_FOUND, prepare
from rag.llm import AIBusy, OwnModel, request_completion
from rag.prompt import cite, remove_citations

BUSY_WAIT_SECONDS = 30
BUSY_ATTEMPTS = 4


def choose(questions: list[dict], everything: bool, limit: int | None = None) -> list[dict]:
    """The same 50 in every run, or all of them. Only the sources in config.

    A limit above 50 goes on past them, so a longer run holds the shorter one."""
    wanted = [q for q in questions if q["source"] in config.QUESTION_SOURCES]
    ordered = sorted(wanted, key=lambda q: q["id"])
    if everything:
        return ordered[:limit]
    rng = random.Random(config.SEED)
    first = rng.sample(ordered, min(config.QUESTIONS, len(ordered)))
    taken = {q["id"] for q in first}
    rest = [q for q in ordered if q["id"] not in taken]
    rng.shuffle(rest)
    return (first + rest)[: limit or config.QUESTIONS]


def timed(call):
    """(result, seconds). A rate limit is waited out, and only the attempt that
    worked is timed."""
    for attempt in range(1, BUSY_ATTEMPTS + 1):
        started = time.monotonic()
        try:
            return call(), time.monotonic() - started
        except (AIBusy, openai.RateLimitError):
            if attempt == BUSY_ATTEMPTS:
                raise
            time.sleep(BUSY_WAIT_SECONDS)


def rag_cost(question: str, tokens_in: int, tokens_out: int) -> float:
    """Embedding the question, plus the answer."""
    return (
        count_tokens([question]) * config.EMBEDDING_PRICE
        + tokens_in * config.CHAT_PRICE_IN
        + tokens_out * config.CHAT_PRICE_OUT
    ) / 1_000_000


def answer(client, question: str, key) -> dict:
    """The app's answer to one question, with what it was based on and what it took."""
    model = OwnModel("openai", config.CHAT_MODEL, key)
    (messages, chunks), search_seconds = timed(
        lambda: prepare(client, model, key, config.SESSION_ID, question)
    )
    text, llm_seconds, tokens_in, tokens_out = NOTHING_FOUND, 0.0, 0, 0
    if chunks:
        response, llm_seconds = timed(lambda: request_completion(model, messages))
        text = (response.choices[0].message.content or "").strip()
        if not text:
            raise ValueError("the model returned an empty answer")
        text = remove_citations(cite(text, chunks)[0])
        tokens_in = response.usage.prompt_tokens
        tokens_out = response.usage.completion_tokens
    return {
        "answer": text,
        "chunks": [chunk["text"] for chunk in chunks],
        "papers_found": [Path(chunk["file_name"]).stem for chunk in chunks],
        "search_seconds": search_seconds,
        "llm_seconds": llm_seconds,
        "total_seconds": search_seconds + llm_seconds,
        "tokens_in": tokens_in,
        "tokens_out": tokens_out,
        "rag_cost": rag_cost(question, tokens_in, tokens_out),
    }


def right_paper(expected: str, found: list[str]) -> int:
    return int(expected in found)


def not_done(questions: list[dict], results: list[dict]) -> list[dict]:
    """A failed answer is tried again."""
    done = {result["id"] for result in results if not result.get("error")}
    return [question for question in questions if question["id"] not in done]


def expected_cost(questions: int, judged: bool) -> float:
    each = config.EXPECTED_RAG_COST + (config.EXPECTED_JUDGE_COST if judged else 0)
    return questions * each


def one(client, question: dict, key, judging) -> dict:
    """The row of one question. A failure is a row too, with 0 for correctness."""
    row = {**question, "expected": question["answer"]}
    try:
        result = answer(client, question["query"], key)
    except Exception as error:  # one failure must not end the run
        print(f"  failed: {type(error).__name__}")
        return {**row, "answer": "", "correctness": 0.0, "error": type(error).__name__}
    result["right_paper"] = right_paper(question["doc_id"], result["papers_found"])
    if judging:
        result |= judge(
            judging, question["query"], question["answer"], result["answer"], result["chunks"]
        )
    return {**row, **result}


def show(row: dict) -> None:
    if row.get("error"):
        return
    found = "yes" if row["right_paper"] else "no"
    print(f"  expected: {row['expected']}")
    print(f"  answer:   {row['answer']}")
    print(
        f"  right paper: {found} | {row['total_seconds']:.1f}s"
        f" (search {row['search_seconds']:.1f}s) | {row['tokens_in']} in,"
        f" {row['tokens_out']} out | ${row['rag_cost']:.5f}"
    )
    if "correctness" in row:
        print(
            f"  correctness: {row['correctness']} | context recall:"
            f" {row['context_recall']} | judge ${row['judge_cost']:.5f}"
        )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--name", required=True, help="a name for the run")
    parser.add_argument("--all", action="store_true", help="every question")
    parser.add_argument("--limit", type=int, help="only the first N, to spend less")
    parser.add_argument("--no-judge", action="store_true", help="answer only")
    parser.add_argument("--resume", action="store_true", help="go on with a stopped run")
    parser.add_argument("--yes", action="store_true", help="do not ask before --all")
    args = parser.parse_args()
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")

    if not re.fullmatch(r"[A-Za-z0-9._-]+", args.name):
        print("A name may hold letters, digits, dots, dashes and _.", file=sys.stderr)
        return 1
    saved = config.DATA / f"run_{args.name}.json"  # keeps the chunks, to judge again
    if saved.exists() and not args.resume:
        print(f"A run called {args.name} exists. Add --resume, or pick another name.",
              file=sys.stderr)
        return 1
    manifest = json.loads(config.MANIFEST.read_text(encoding="utf-8"))
    chosen = choose(manifest["questions"], args.all, args.limit)
    results = json.loads(saved.read_text(encoding="utf-8")) if saved.exists() else []
    questions = not_done(chosen, results)
    waiting = {question["id"] for question in questions}
    results = [row for row in results if row["id"] not in waiting]
    print(f"{len(results)} already answered, {len(questions)} to go")
    if args.all:
        cost = expected_cost(len(questions), not args.no_judge)
        print(f"Expected cost: about ${cost:.2f}")
        if not agreed(args.yes):
            print("Nothing was run.")
            return 0

    key = database.openai_api_key()
    client = LocalClient(database.start())
    judging = None if args.no_judge else judge_model(key)
    folder = run_folder(args.name, args.resume)
    try:
        for number, question in enumerate(questions, start=1):
            print(f"\n{number}/{len(questions)} [{question['source']}] {question['query']}")
            row = one(client, question, key, judging)
            results.append(row)
            saved.write_text(json.dumps(results, indent=1), encoding="utf-8")
            write_rows(folder, results)
            show(row)
    finally:  # a stopped run has a summary of what it did
        client.close()
        write_rows(folder, results)
        summary = write_summary(folder, args.name, results)
    print(f"\n{describe(summary)}\nSaved in {folder}")
    return 1 if summary["failures"] else 0


if __name__ == "__main__":
    sys.exit(main())
