"""Upload, list, show, download, reprocess and delete documents.

The API only stores the file and its row. The worker processes it.
"""

import logging
import uuid
from uuid import UUID

from fastapi import APIRouter, BackgroundTasks, Depends, File, Query, Response, UploadFile
from postgrest.exceptions import APIError

from api.auth import CurrentUser, current_user
from api.config import Settings, get_settings
from api.errors import ApiError
from api.files import clean_name, read_checked
from api.limits import count_upload, database_limit, upload_lock
from api.routes.common import not_found, page, require_session
from api.schemas import Document, DocumentList, DownloadLink, UploadedDocument
from api.wake import wake_worker

BUCKET = "documents"
LINK_SECONDS = 60

router = APIRouter(prefix="/api", tags=["documents"])
log = logging.getLogger("api")


def storage_error(action: str, error: Exception) -> ApiError:
    log.error("could not %s a file: %s", action, type(error).__name__)
    return ApiError(502, "STORAGE_ERROR", f"Could not {action} the file. Please try again.")


def get_row(user: CurrentUser, document_id: UUID) -> dict:
    rows = user.client.table("documents").select("*").eq("id", str(document_id)).execute()
    if not rows.data:
        raise not_found("Document")
    return rows.data[0]


@router.post("/sessions/{session_id}/documents", status_code=202)
def upload_document(
    session_id: UUID,
    file: UploadFile = File(...),
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> UploadedDocument:
    require_session(user, session_id)
    count_upload(user.id, settings)
    with upload_lock(user.id):
        return store_upload(session_id, file, user, settings)


def store_upload(
    session_id: UUID, file: UploadFile, user: CurrentUser, settings: Settings
) -> UploadedDocument:
    count = user.client.table("documents").select("id", count="exact", head=True).execute()
    if (count.count or 0) >= settings.max_documents:
        raise ApiError(
            429, "DOCUMENT_LIMIT", f"You can keep up to {settings.max_documents} documents."
        )
    file_name = clean_name(file.filename or "")
    content_type, data = read_checked(file_name, file.file, settings.max_file_bytes)

    document_id = str(uuid.uuid4())
    path = f"{user.id}/{document_id}"  # built from ids only
    bucket = user.client.storage.from_(BUCKET)
    try:
        bucket.upload(path, data, {"content-type": content_type})
    except Exception as error:
        raise storage_error("save", error) from error
    try:
        rows = (
            user.client.table("documents")
            .insert({"id": document_id, "session_id": str(session_id), "file_name": file_name})
            .execute()
        )
    except Exception as refused:
        try:
            bucket.remove([path])  # a file without a row would be unreachable
        except Exception as error:
            log.error("left a file without a row, document %s: %s", document_id, type(error).__name__)
        if isinstance(refused, APIError) and (limit := database_limit(refused)):
            raise limit from refused
        raise
    return UploadedDocument(**rows.data[0])


@router.get("/sessions/{session_id}/documents")
def list_documents(
    session_id: UUID,
    background: BackgroundTasks,
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0),
    user: CurrentUser = Depends(current_user),
    settings: Settings = Depends(get_settings),
) -> DocumentList:
    """Newest first."""
    require_session(user, session_id)

    def query(columns, **options):
        table = user.client.table("documents")
        return table.select(columns, **options).eq("session_id", str(session_id))

    documents = DocumentList(**page(query, limit, offset))
    if settings.worker_url and any(d.status in ("uploaded", "processing") for d in documents.items):
        background.add_task(wake_worker, settings.worker_url)  # runs after the reply is sent
    return documents


@router.get("/documents/{document_id}")
def get_document(document_id: UUID, user: CurrentUser = Depends(current_user)) -> Document:
    return Document(**get_row(user, document_id))


@router.get("/documents/{document_id}/download")
def download_document(
    document_id: UUID, user: CurrentUser = Depends(current_user)
) -> DownloadLink:
    row = get_row(user, document_id)
    try:
        link = user.client.storage.from_(BUCKET).create_signed_url(
            f"{user.id}/{row['id']}", LINK_SECONDS, {"download": row["file_name"]}
        )
    except Exception as error:
        raise storage_error("download", error) from error
    return DownloadLink(url=link["signedURL"], expires_in=LINK_SECONDS)


@router.post("/documents/{document_id}/ingest", status_code=202)
def ingest_again(document_id: UUID, user: CurrentUser = Depends(current_user)) -> UploadedDocument:
    """Put a ready or failed document back in the worker's queue."""
    try:
        queued = user.client.rpc("requeue_document", {"p_document_id": str(document_id)}).execute()
    except APIError as error:
        if limit := database_limit(error):
            raise limit from error
        raise
    # False means either not this user's document, or already in the queue
    row = get_row(user, document_id)
    if not queued.data:
        raise ApiError(409, "ALREADY_PROCESSING", "This document is already being processed.")
    return UploadedDocument(**row)


@router.delete("/documents/{document_id}", status_code=204)
def delete_document(document_id: UUID, user: CurrentUser = Depends(current_user)) -> Response:
    """Remove the file first. Chunks go with the row."""
    row = get_row(user, document_id)
    try:
        user.client.storage.from_(BUCKET).remove([f"{user.id}/{row['id']}"])
    except Exception as error:
        raise storage_error("delete", error) from error
    user.client.table("documents").delete().eq("id", row["id"]).execute()
    return Response(status_code=204)
