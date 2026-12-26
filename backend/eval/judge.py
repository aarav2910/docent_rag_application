"""Score one answer with DeepEval. Nothing here counts towards latency."""

import os

# Before deepeval is imported: no telemetry, and no .env files read on its own
os.environ["DEEPEVAL_TELEMETRY_OPT_OUT"] = "YES"
os.environ["DEEPEVAL_DISABLE_DOTENV"] = "1"

from deepeval.metrics import ContextualRecallMetric, GEval
from deepeval.models import OpenAIModel
from deepeval.test_case import LLMTestCase, SingleTurnParams
from pydantic import SecretStr

from eval import config

# Fixed, so that every run is judged by the same steps
CORRECTNESS_STEPS = [
    "Check that the facts in the actual output agree with those in the expected output."
    " A contradiction lowers the score heavily.",
    "Lower the score for each key fact of the expected output that is missing.",
    "Do not lower the score for different wording, order or length, or for extra detail"
    " that does not contradict the expected output.",
    "If the actual output only says it could not find the answer, the score is 0.",
]


def judge_model(key: SecretStr) -> OpenAIModel:
    return OpenAIModel(model=config.JUDGE_MODEL, api_key=key.get_secret_value())


def measure(metric, case: LLMTestCase) -> tuple[float | None, float]:
    """(score, cost). A failed call leaves the score empty."""
    try:
        metric.measure(case, _show_indicator=False)
        score = float(metric.score)
    except Exception as error:
        print(f"  judge failed: {type(error).__name__}")
        score = None
    return score, float(metric.evaluation_cost or 0)


def judge_recall(
    model, question: str, expected: str, answer: str, chunks: list[str]
) -> tuple[float | None, float]:
    """(context recall, cost). The metric never sees the question, so the expected
    answer is worded to include it: "Yes." alone can be found in no passage."""
    if not chunks:
        return 0.0, 0.0  # nothing was found, so nothing was recalled
    case = LLMTestCase(
        input=question,
        actual_output=answer,
        expected_output=f'The answer to the question "{question}" is: {expected}',
        retrieval_context=chunks,
    )
    metric = ContextualRecallMetric(model=model, include_reason=False, async_mode=False)
    return measure(metric, case)


def judge(model, question: str, expected: str, answer: str, chunks: list[str]) -> dict:
    case = LLMTestCase(
        input=question,
        actual_output=answer,
        expected_output=expected,
    )
    correctness = GEval(
        name="Correctness",
        evaluation_steps=CORRECTNESS_STEPS,
        evaluation_params=[
            SingleTurnParams.INPUT,
            SingleTurnParams.ACTUAL_OUTPUT,
            SingleTurnParams.EXPECTED_OUTPUT,
        ],
        model=model,
        async_mode=False,
    )
    score, cost = measure(correctness, case)
    recall, recall_cost = judge_recall(model, question, expected, answer, chunks)
    return {
        "correctness": score,
        "correctness_reason": getattr(correctness, "reason", None),
        "context_recall": recall,
        "judge_cost": cost + recall_cost,
    }
