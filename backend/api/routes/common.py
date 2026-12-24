"""Shared by the route files."""

from postgrest.exceptions import APIError

from api.auth import CurrentUser
from api.errors import ApiError

# PostgREST's answer to an offset past the last row
RANGE_NOT_SATISFIABLE = "PGRST103"


def not_found(what: str) -> ApiError:
    return ApiError(404, "NOT_FOUND", f"{what} not found.")


def require_session(user: CurrentUser, session_id) -> None:
    """Raise 404 unless this user has the session."""
    rows = user.client.table("sessions").select("id").eq("id", str(session_id)).execute()
    if not rows.data:
        raise not_found("Session")


def page(query, limit: int, offset: int) -> dict:
    """One page, newest first, as {"items", "total"}.

    `query(columns, **options)` starts a new filtered select.
    """
    try:
        rows = (
            query("*", count="exact")
            .order("created_at", desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
    except APIError as error:
        if error.code != RANGE_NOT_SATISFIABLE:
            raise
        total = query("id", count="exact", head=True).execute()
        return {"items": [], "total": total.count or 0}
    return {"items": rows.data, "total": rows.count or 0}
