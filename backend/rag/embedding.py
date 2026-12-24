"""Turn texts into vectors with a model that runs locally.

The worker embeds chunks with it and the API embeds questions, so both always
use the same model and settings.
"""

from functools import lru_cache

import numpy as np

EMBEDDING_MODEL = "BAAI/bge-small-en-v1.5"
DIMENSIONS = 384  # must match vector(384) in the chunks table
BATCH_SIZE = 32
# The model expects this in front of questions, and never in front of chunks
QUESTION_PREFIX = "Represent this sentence for searching relevant passages: "


@lru_cache(maxsize=1)
def load_model():
    """Load the model once. The worker and the API call this when they start."""
    from sentence_transformers import SentenceTransformer  # slow to import

    return SentenceTransformer(EMBEDDING_MODEL)


def embed(texts: list[str]) -> np.ndarray:
    """One normalised vector per text, in the same order."""
    if not texts:
        return np.empty((0, DIMENSIONS), dtype=np.float32)
    return load_model().encode(
        texts,
        batch_size=BATCH_SIZE,
        normalize_embeddings=True,
        show_progress_bar=False,
    )


def embed_question(question: str) -> list[float]:
    return [float(number) for number in embed([QUESTION_PREFIX + question])[0]]
