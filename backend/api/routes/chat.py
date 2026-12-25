"""Ask a question, and read the chat history of a session."""

import logging
from datetime import datetime, timezone
from uuid import UUID

from fastapi import APIRouter, Depends, Query

from api.auth import CurrentUser, current_user
from api.config import Settings, get_settings
from api.limits import count_own_question, count_question
from rag.answer import answer_question
from rag.llm import OwnModel
from api.routes.common import page, require_session
from api.schemas import ChatRequest, Message, MessageList

router = APIRouter(prefix="/api/sessions", tags=["chat"])
log = logging.getLogger("api")


@router.post("/{session_id}/chat")
def chat(
    session_id: UUID,
    body: ChatRequest,
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> Message:
    require_session(user, session_id)
    # Failed answers count too
    if body.model is None:
        count_question(user.id, settings)
        llm = settings
    else:
        count_own_question(user.id, settings)
        llm = OwnModel(body.model.provider, body.model.name, body.model.api_key)
    answer, sources = answer_question(user.client, llm, str(session_id), body.question)
    values = {
        "session_id": str(session_id),
        "question": body.question,
        "answer": answer,
        "sources": sources,
    }
    try:
        row = user.client.table("messages").insert(values).execute().data[0]
    except Exception as error:  # the user still gets the answer
        log.error("could not save a message: %s", type(error).__name__)
        row = {**values, "id": None, "created_at": datetime.now(timezone.utc)}
    return Message(**row)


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
