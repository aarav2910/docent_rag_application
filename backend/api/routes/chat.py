"""Ask a question, and read the chat history of a session."""

import json
import logging
import traceback
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import StreamingResponse

from api.auth import CurrentUser, current_user
from api.config import Settings, get_settings
from api.errors import ApiError, ai_error
from api.limits import count_question
from rag.answer import answer_question, prepare, stream_answer
from rag.llm import AIError, LLMSettings, OwnModel
from rag.moderation import QUESTION_TIMEOUT_SECONDS, is_blocked
from api.routes.common import page, require_session
from api.schemas import ChatRequest, Message, MessageList

router = APIRouter(prefix="/api/sessions", tags=["chat"])
log = logging.getLogger("api")


def start_question(
    session_id: UUID, body: ChatRequest, user: CurrentUser, settings: Settings
) -> LLMSettings:
    """Check the session, the limit and the question itself, and return the model
    to answer with."""
    require_session(user, session_id)
    # Failed and refused questions count too
    count_question(user.client, settings, own_key=body.model is not None)
    key = settings.openai_api_key
    if is_blocked([body.question], key, timeout=QUESTION_TIMEOUT_SECONDS, retries=0):
        raise ApiError(400, "BLOCKED", "This question can't be answered because of its content.")
    if body.model is None:
        return settings
    return OwnModel(body.model.provider, body.model.name, body.model.api_key)


def save_message(
    user: CurrentUser, session_id: UUID, question: str, answer: str, sources: list[dict]
) -> Message:
    values = {
        "session_id": str(session_id),
        "question": question,
        "answer": answer,
        "sources": sources,
    }
    try:
        row = user.client.table("messages").insert(values).execute().data[0]
    except Exception as error:  # the user still gets the answer
        log.error("could not save a message: %s", type(error).__name__)
        row = {**values, "id": None, "created_at": datetime.now(timezone.utc)}
    return Message(**row)


@router.post("/{session_id}/chat")
def chat(
    session_id: UUID,
    body: ChatRequest,
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> Message:
    llm = start_question(session_id, body, user, settings)
    answer, sources = answer_question(
        user.client, llm, settings.openai_api_key, str(session_id), body.question
    )
    return save_message(user, session_id, body.question, answer, sources)


def line(kind: str, **values) -> str:
    return json.dumps({"type": kind, **values}) + "\n"


@router.post("/{session_id}/chat/stream", response_class=StreamingResponse)
def chat_stream(
    session_id: UUID,
    body: ChatRequest,
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    """Like `chat`, but sends the answer as it is written, one JSON object a line."""
    llm = start_question(session_id, body, user, settings)
    # Done before the response starts, so a failure here is an ordinary error
    messages, chunks = prepare(
        user.client, llm, settings.openai_api_key, str(session_id), body.question
    )

    def lines():
        try:
            for part in stream_answer(llm, messages, chunks):
                if isinstance(part, str):
                    yield line("delta", text=part)
                    continue
                message = save_message(user, session_id, body.question, *part)
                yield line("done", message=message.model_dump(mode="json"))
        except AIError as error:
            _, code, message = ai_error(error)
            yield line("error", code=code, message=message)
        except Exception as error:  # the status is sent, so a line has to say it
            log.error(
                "stream failed: %s\n%s",
                type(error).__name__,
                "".join(traceback.format_tb(error.__traceback__)).rstrip(),
            )
            yield line("error", code="INTERNAL_ERROR", message="Something went wrong.")

    return StreamingResponse(lines(), media_type="application/x-ndjson")


@router.get("/{session_id}/messages")
def list_messages(
    session_id: UUID,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(current_user),
) -> MessageList:
    """Newest first, so the first page holds the latest exchanges."""
    require_session(user, session_id)

    def query(columns, **options):
        table = user.client.table("messages")
        return table.select(columns, **options).eq("session_id", str(session_id))

    return MessageList(**page(query, limit, offset))
