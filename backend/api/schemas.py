"""Request and response models."""

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, StringConstraints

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


class ChatRequest(BaseModel):
    question: Question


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
