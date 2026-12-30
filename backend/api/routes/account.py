"""Delete the signed-in user's account and everything they stored.

Uses the user's own client, so it can only reach their own files and account.
"""

import logging

from fastapi import APIRouter, Depends, Response

from api.auth import CurrentUser, current_user
from api.errors import ApiError

BUCKET = "documents"
FILES_PER_REQUEST = 100

router = APIRouter(prefix="/api/me", tags=["account"])
log = logging.getLogger("api")


def remove_all_files(user: CurrentUser) -> None:
    """Lists the folder instead of the rows, so a file without a row goes too."""
    bucket = user.client.storage.from_(BUCKET)
    while True:
        files = bucket.list(user.id, {"limit": FILES_PER_REQUEST})
        if not files:
            return
        # Stop if nothing is removed, or the same files would be listed forever
        if not bucket.remove([f"{user.id}/{file['name']}" for file in files]):
            raise RuntimeError("files were not removed")


@router.delete("", status_code=204)
def delete_account(user: CurrentUser = Depends(current_user)) -> Response:
    """Remove the files first. supabase/account.sql removes the user and the rows."""
    try:
        remove_all_files(user)
    except Exception as error:
        # Keeping the account means the user can try again
        log.error("could not remove account files: %s", type(error).__name__)
        raise ApiError(
            502, "STORAGE_ERROR", "Could not delete your files. Please try again."
        ) from error
    user.client.rpc("delete_my_account", {}).execute()
    return Response(status_code=204)
