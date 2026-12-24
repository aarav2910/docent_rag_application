"""Create, list, rename and delete sessions.

Every query goes through the user's own client, so another user's session
is simply not found.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, Query, Response

from api.auth import CurrentUser, current_user
from api.errors import ApiError
from api.routes.common import not_found, page, require_session
from api.schemas import Session, SessionCreate, SessionList, SessionRename

BUCKET = "documents"
FILES_PER_REQUEST = 100
ROWS_PER_REQUEST = 1000

router = APIRouter(prefix="/api/sessions", tags=["sessions"])
log = logging.getLogger("api")


@router.post("", status_code=201)
def create_session(
    body: SessionCreate | None = None, user: CurrentUser = Depends(current_user)
) -> Session:
    title = (body or SessionCreate()).title
    # Only title may be sent. The database fills in the owner.
    rows = user.client.table("sessions").insert({"title": title}).execute()
    return Session(**rows.data[0])


@router.get("")
def list_sessions(
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(current_user),
) -> SessionList:
    """Newest first."""

    def query(columns, **options):
        return user.client.table("sessions").select(columns, **options)

    return SessionList(**page(query, limit, offset))


@router.patch("/{session_id}")
def rename_session(
    session_id: UUID, body: SessionRename, user: CurrentUser = Depends(current_user)
) -> Session:
    rows = (
        user.client.table("sessions")
        .update({"title": body.title})
        .eq("id", str(session_id))
        .execute()
    )
    if not rows.data:
        raise not_found("Session")
    return Session(**rows.data[0])


def document_ids(user: CurrentUser, session_id: UUID) -> list[str]:
    """Every document in the session, however many requests that takes."""
    ids: list[str] = []
    while True:
        rows = (
            user.client.table("documents")
            .select("id")
            .eq("session_id", str(session_id))
            .order("id")
            .range(len(ids), len(ids) + ROWS_PER_REQUEST - 1)
            .execute()
        )
        if not rows.data:
            return ids
        ids += [row["id"] for row in rows.data]


@router.delete("/{session_id}", status_code=204)
def delete_session(session_id: UUID, user: CurrentUser = Depends(current_user)) -> Response:
    """Remove the files first. The row takes documents, chunks and messages with it."""
    require_session(user, session_id)
    paths = [f"{user.id}/{document_id}" for document_id in document_ids(user, session_id)]
    bucket = user.client.storage.from_(BUCKET)
    try:
        for start in range(0, len(paths), FILES_PER_REQUEST):
            bucket.remove(paths[start : start + FILES_PER_REQUEST])
    except Exception as error:
        # Keeping the row means the user can try again
        log.error("could not remove session files: %s", type(error).__name__)
        raise ApiError(
            502, "STORAGE_ERROR", "Could not delete the files. Please try again."
        ) from error
    user.client.table("sessions").delete().eq("id", str(session_id)).execute()
    return Response(status_code=204)
