"""Settings of the evaluation. See .claude/specs/rag-eval.md."""

from pathlib import Path

from rag.embedding import DIMENSIONS, EMBEDDING_MODEL  # noqa: F401  (the app's own)

SEED = 42
QUESTIONS = 50  # in a run without --all
# Only questions answered by the text: the app reads no images and flattens tables
QUESTION_SOURCES = ("text",)

CHAT_MODEL = "gpt-4.1-mini"
JUDGE_MODEL = "gpt-6-luna"
# Measured over 459 questions, to say what a run will cost before it starts
EXPECTED_RAG_COST = 0.0010  # per question
EXPECTED_JUDGE_COST = 0.0005
# US dollars per 1M tokens
CHAT_PRICE_IN = 0.40
CHAT_PRICE_OUT = 1.60
EMBEDDING_PRICE = 0.02

HERE = Path(__file__).resolve().parent
DATA = HERE / "data"  # not in Git
METADATA = DATA / "dataset"
PDFS = DATA / "pdfs"
MANIFEST = DATA / "manifest.json"
DATABASE = DATA / "db"
# The one user and session that hold every paper
USER_ID = "00000000-0000-0000-0000-000000000001"
SESSION_ID = "00000000-0000-0000-0000-000000000002"
RESULTS = HERE / "results"
