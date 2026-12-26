"""Judge context recall again for a saved run, without answering again.

    python -m eval.rejudge eval/data/run_baseline.json

Writes <name>_rejudged.json beside it. The old score is kept as context_recall_old.
"""

import argparse
import json
import sys
from pathlib import Path

from eval import database
from eval.judge import judge_model, judge_recall


def rejudge(model, rows: list[dict], output: Path) -> list[dict]:
    """Saved after each row, so a stopped run keeps what it paid for."""
    done = []
    for number, row in enumerate(rows, start=1):
        score, cost = judge_recall(
            model, row["query"], row["expected"], row["answer"], row["chunks"]
        )
        done.append(
            {
                **row,
                "context_recall_old": row["context_recall"],
                "context_recall": score,
                "rejudge_cost": cost,
            }
        )
        output.write_text(json.dumps(done, indent=1), encoding="utf-8")
        print(f"{number}/{len(rows)} {row['context_recall']} -> {score}", flush=True)
    return done


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("run", type=Path, help="a saved run, data/run_<name>.json")
    args = parser.parse_args()
    output = args.run.with_name(f"{args.run.stem}_rejudged.json")
    if output.exists():
        print(f"{output} exists. Move it away to judge again.", file=sys.stderr)
        return 1
    rows = json.loads(args.run.read_text(encoding="utf-8"))
    done = rejudge(judge_model(database.openai_api_key()), rows, output)
    print(f"Saved {output}, ${sum(row['rejudge_cost'] for row in done):.4f}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
