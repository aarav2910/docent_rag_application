"""Request and response models."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, SecretStr, StringConstraints, field_validator

# Postgres cannot store the NUL character
Title = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=100, pattern=r"^[^\x00]*$"),
]


class SessionCreate(BaseModel):
    title: Title = "New session"


class SessionRename(BaseModel):
    title: Title


class Session(BaseModel):
    id: UUID
    title: str
    created_at: datetime


class UploadedDocument(BaseModel):
    id: UUID
    file_name: str
    status: str


class Document(UploadedDocument):
    session_id: UUID
    chunk_count: int | None = None
    error: str | None = None
    created_at: datetime


class DocumentList(BaseModel):
    items: list[Document]
    total: int


class DownloadLink(BaseModel):
    url: str
    expires_in: int


class SessionList(BaseModel):
    items: list[Session]
    total: int


class Health(BaseModel):
    status: str


class Usage(BaseModel):
    documents: int
    questions_today: int


class Limits(BaseModel):
    documents: int
    questions_per_minute: int
    questions_per_day: int
    uploads_per_minute: int


class Me(BaseModel):
    id: str
    email: str | None
    usage: Usage
    limits: Limits


Question = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000, pattern=r"^[^\x00]*$"),
]


class ModelChoice(BaseModel):
    """The user's own model. The key is used for one request and never kept."""

    provider: Literal["openai", "gemini", "anthropic"]
    name: Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9._:/-]{1,100}$")]
    api_key: SecretStr

    @field_validator("api_key")
    @classmethod
    def fits_in_a_header(cls, key: SecretStr) -> SecretStr:
        value = key.get_secret_value()
        if not (0 < len(value) <= 500 and all("!" <= c <= "~" for c in value)):
            raise ValueError("not an API key")
        return key


class ChatRequest(BaseModel):
    question: Question
    model: ModelChoice | None = None  # None: the app's free model


class Source(BaseModel):
    number: int
    document_id: UUID
    file_name: str
    heading: str | None = None
    page_start: int | None = None
    page_end: int | None = None
    text: str


class Message(BaseModel):
    id: UUID | None
    question: str
    answer: str
    sources: list[Source]
    created_at: datetime


class MessageList(BaseModel):
    items: list[Message]
    total: int
