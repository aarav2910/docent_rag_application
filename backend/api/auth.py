"""The current user, and a Supabase client that acts as that user."""

from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from supabase import Client, ClientOptions, create_client
from supabase_auth.errors import AuthApiError

from api.config import Settings, get_settings
from api.errors import not_signed_in

bearer = HTTPBearer(auto_error=False, description="Supabase access token")


@dataclass
class CurrentUser:
    id: str
    email: str | None
    client: Client  # every query and file call through it obeys the database rules


def create_user_client(settings: Settings, token: str) -> Client:
    """A new client for one request. It carries the token, so never share it."""
    return create_client(
        settings.supabase_url,
        settings.supabase_publishable_key,
        options=ClientOptions(
            headers={"Authorization": f"Bearer {token}"},
            persist_session=False,
            auto_refresh_token=False,
        ),
    )


def current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    settings: Settings = Depends(get_settings),
) -> CurrentUser:
    # A real token is plain ASCII, and anything else cannot be sent in a header
    if credentials is None or not credentials.credentials.isascii():
        raise not_signed_in()
    token = credentials.credentials
    client = create_user_client(settings, token)
    try:
        response = client.auth.get_user(token)
    except AuthApiError as error:
        if error.status in (400, 401, 403, 404):
            raise not_signed_in() from error
        raise  # Supabase is in trouble, which is not the user's sign-in failing
    if response is None or response.user is None:
        raise not_signed_in()
    return CurrentUser(id=response.user.id, email=response.user.email, client=client)
