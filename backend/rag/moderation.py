"""Ask OpenAI's free moderation whether text may be processed.

Called for every question and for the text of every uploaded document, with the
app's own key, since that is the account the text is sent from.
"""

import logging

import openai
from pydantic import SecretStr

from rag.llm import AIBusy, AIError

MODERATION_MODEL = "omni-moderation-latest"
# Only what is clearly harmful. Ordinary documents about history, medicine or law
# are often "flagged" for violence or sex, so the flag alone is not used.
BLOCKED = (
    "sexual/minors",
    "hate/threatening",
    "harassment/threatening",
    "illicit/violent",
    "self-harm/instructions",
)
BASE_URL = "https://api.openai.com/v1"
BATCH_SIZE = 32
QUESTION_TIMEOUT_SECONDS = 10
log = logging.getLogger("rag")


def is_blocked(
    texts: list[str], api_key: SecretStr, timeout: float = 60, retries: int = 5
) -> bool:
    """Raises AIError if it cannot be checked, so nothing gets through unchecked."""
    try:
        client = openai.OpenAI(
            base_url=BASE_URL,
            api_key=api_key.get_secret_value(),
            timeout=timeout,
            max_retries=retries,
        )
        for start in range(0, len(texts), BATCH_SIZE):
            response = client.moderations.create(
                model=MODERATION_MODEL, input=texts[start : start + BATCH_SIZE]
            )
            for result in response.results:
                categories = result.categories.model_dump(by_alias=True)
                if any(categories[name] for name in BLOCKED):
                    return True
        return False
    except Exception as error:
        # The message could quote the text, so only the type is logged
        log.error("moderation call failed: %s", type(error).__name__)
        if isinstance(error, openai.RateLimitError):
            raise AIBusy() from error
        raise AIError() from error
