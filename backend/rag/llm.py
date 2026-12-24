"""Call the LLM through its OpenAI-compatible API."""

import logging

from typing import Protocol

import openai
from pydantic import SecretStr

TIMEOUT_SECONDS = 30
MAX_TOKENS = 1500
log = logging.getLogger("rag")


class LLMSettings(Protocol):
    llm_base_url: str
    llm_model: str
    llm_api_key: SecretStr


class AIError(Exception):
    """The LLM could not answer."""


class AIBusy(AIError):
    """The LLM's own limit is reached."""


def ask_llm(settings: LLMSettings, messages: list[dict]) -> str:
    try:
        # No automatic retries, so the timeout is the longest a user waits
        client = openai.OpenAI(
            base_url=settings.llm_base_url,
            api_key=settings.llm_api_key.get_secret_value(),
            timeout=TIMEOUT_SECONDS,
            max_retries=0,
        )
        response = client.chat.completions.create(
            model=settings.llm_model,
            messages=messages,
            temperature=0,
            max_tokens=MAX_TOKENS,
        )
        answer = (response.choices[0].message.content or "").strip()
    except openai.RateLimitError as error:
        raise AIBusy() from error
    except Exception as error:
        # The message could quote the prompt, so only the type is logged
        log.error("LLM call failed: %s", type(error).__name__)
        raise AIError() from error
    if not answer:
        log.error("LLM call failed: empty answer")
        raise AIError()
    return answer
