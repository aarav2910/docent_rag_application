"""The one shape every error is returned in."""

from fastapi.responses import JSONResponse

from rag.llm import AIBusy, AIError, OwnKeyError


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str, headers=None) -> JSONResponse:
    return JSONResponse(
        {"error": {"code": code, "message": message}}, status_code=status, headers=headers
    )


def ai_error(error: AIError) -> tuple[int, str, str]:
    """The status, code and message to report when the LLM could not answer."""
    if isinstance(error, OwnKeyError):
        # Not 401: the website would take that as being signed out
        return 400, "MODEL_ERROR", str(error)
    if isinstance(error, AIBusy):
        return 429, "AI_BUSY", "The AI service is busy. Please try again soon."
    return 502, "AI_ERROR", "The AI service could not answer. Please try again."


def not_signed_in() -> ApiError:
    return ApiError(401, "NOT_SIGNED_IN", "Please sign in.")
