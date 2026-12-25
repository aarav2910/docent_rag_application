"""Turn texts into vectors with OpenAI's embedding API.

The worker embeds chunks with it and the API embeds questions, so both always
use the same model and settings. The caller passes the app's own key, never a
key a user brought for chat.
"""

import logging

import numpy as np
import openai
from pydantic import SecretStr

from rag.llm import AIBusy, AIError

EMBEDDING_MODEL = "text-embedding-3-small"
DIMENSIONS = 384  # must match vector(384) in the chunks table
BASE_URL = "https://api.openai.com/v1"
BATCH_SIZE = 100  # well within what one request may hold
# A user is waiting for a question, so it fails fast. A document can wait.
QUESTION_TIMEOUT_SECONDS = 10
CHUNK_TIMEOUT_SECONDS = 60
CHUNK_RETRIES = 5
log = logging.getLogger("rag")


def embed(
    texts: list[str],
    api_key: SecretStr,
    timeout: float = CHUNK_TIMEOUT_SECONDS,
    retries: int = CHUNK_RETRIES,
) -> np.ndarray:
    """One normalised vector per text, in the same order. Raises AIError.

    A retry waits longer each time, and as long as a rate limit asks for.
    """
    if not texts:
        return np.empty((0, DIMENSIONS), dtype=np.float32)
    try:
        client = openai.OpenAI(
            base_url=BASE_URL,
            api_key=api_key.get_secret_value(),
            timeout=timeout,
            max_retries=retries,
        )
        vectors = []
        for start in range(0, len(texts), BATCH_SIZE):
            batch = texts[start : start + BATCH_SIZE]
            response = client.embeddings.create(
                model=EMBEDDING_MODEL, input=batch, dimensions=DIMENSIONS
            )
            if len(response.data) != len(batch):
                raise ValueError("wrong number of vectors")
            vectors += [item.embedding for item in sorted(response.data, key=lambda d: d.index)]
        return np.array(vectors, dtype=np.float32)
    except Exception as error:
        # The message could quote the text, so only the type is logged
        log.error("embedding call failed: %s", type(error).__name__)
        if isinstance(error, openai.RateLimitError):
            raise AIBusy() from error
        raise AIError() from error


def embed_question(question: str, api_key: SecretStr) -> list[float]:
    vector = embed([question], api_key, timeout=QUESTION_TIMEOUT_SECONDS, retries=0)[0]
    return [float(number) for number in vector]
