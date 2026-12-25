"""Call the LLM through its OpenAI-compatible API."""

import logging
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from typing import Protocol

import openai
from pydantic import SecretStr

TIMEOUT_SECONDS = 30
MAX_TOKENS = 1500
# A user's own model may think before it answers, which takes time and tokens
OWN_TIMEOUT_SECONDS = 90
OWN_MAX_TOKENS = 8000
# Fixed here, so a user can never point the server at another address
PROVIDERS = {
    "openai": "https://api.openai.com/v1",
    "gemini": "https://generativelanguage.googleapis.com/v1beta/openai/",
    "anthropic": "https://api.anthropic.com/v1/",
}
log = logging.getLogger("rag")


class LLMSettings(Protocol):
    llm_base_url: str
    llm_model: str
    llm_api_key: SecretStr


@dataclass
class OwnModel:
    """A provider and model the user chose, paid for with the user's key."""

    provider: str
    llm_model: str
    llm_api_key: SecretStr

    @property
    def llm_base_url(self) -> str:
        return PROVIDERS[self.provider]


class AIError(Exception):
    """The LLM could not answer."""


class AIBusy(AIError):
    """The LLM's own limit is reached."""


class OwnKeyError(AIError):
    """The user's own key or model did not work. The message can be shown."""


def own_key_message(error: Exception) -> str:
    if isinstance(error, (openai.AuthenticationError, openai.PermissionDeniedError)):
        return "Your API key was rejected. Check it under Model."
    if isinstance(error, openai.NotFoundError):
        return "That model was not found. Check its name under Model."
    if isinstance(error, openai.RateLimitError):
        return "Your provider says your key has reached its limit or has no credit."
    if isinstance(error, openai.BadRequestError):
        return "Your provider refused the request. Check your key and model under Model."
    return "Your model could not answer. Please try again."


def options(settings: LLMSettings) -> dict:
    """What differs between the app's model and a user's own."""
    if not isinstance(settings, OwnModel):
        return {"temperature": 0, "max_tokens": MAX_TOKENS}
    # Several newer models refuse a temperature
    if settings.provider == "gemini":
        return {}
    return {"max_completion_tokens": OWN_MAX_TOKENS}


def request_completion(
    settings: LLMSettings, messages: list[dict], timeout: float | None = None, **extra
):
    own = isinstance(settings, OwnModel)
    # No automatic retries, so the timeout is the longest a user waits
    client = openai.OpenAI(
        base_url=settings.llm_base_url,
        api_key=settings.llm_api_key.get_secret_value(),
        timeout=timeout or (OWN_TIMEOUT_SECONDS if own else TIMEOUT_SECONDS),
        max_retries=0,
    )
    return client.chat.completions.create(
        model=settings.llm_model,
        messages=messages,
        **options(settings),
        **extra,
    )


@contextmanager
def llm_errors(settings: LLMSettings):
    """Turns whatever goes wrong in a call into an AIError."""
    own = isinstance(settings, OwnModel)
    try:
        yield
    except Exception as error:
        if isinstance(error, openai.RateLimitError) and not own:
            raise AIBusy() from error
        # The message could quote the prompt, so only the type is logged
        log.error("LLM call failed: %s", type(error).__name__)
        if own:
            raise OwnKeyError(own_key_message(error)) from error
        raise AIError() from error


def empty_answer() -> AIError:
    log.error("LLM call failed: empty answer")
    return AIError()


def ask_llm(settings: LLMSettings, messages: list[dict], timeout: float | None = None) -> str:
    with llm_errors(settings):
        response = request_completion(settings, messages, timeout)
        answer = (response.choices[0].message.content or "").strip()
    if not answer:
        raise empty_answer()
    return answer


def stream_llm(settings: LLMSettings, messages: list[dict]) -> Iterator[str]:
    """The answer in pieces, as the model writes it. Raises AIError at any point,
    including at the end of an answer that turned out empty."""
    empty = True
    with llm_errors(settings):
        with closing(request_completion(settings, messages, stream=True)) as stream:
            for chunk in stream:
                # Some providers also send pieces with no choice or no text
                text = chunk.choices[0].delta.content if chunk.choices else None
                if text:
                    empty = empty and not text.strip()
                    yield text
    if empty:
        raise empty_answer()
