"""The API the website uses. Run from backend/:

    uvicorn api.main:app --reload --no-access-log
"""

import logging
import time
import traceback
import uuid
from contextlib import asynccontextmanager

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from starlette.exceptions import HTTPException

from api.auth import CurrentUser, current_user
from api.body_limit import BodyLimit
from api.config import Settings, get_settings
from api.errors import ApiError, error_response
from api.files import too_large
from api.limits import questions
from rag.embedding import load_model
from rag.llm import AIBusy, AIError, OwnKeyError
from api.routes import chat, documents, sessions
from api.schemas import Health, Limits, Me, Usage

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
# These log full request URLs at INFO
logging.getLogger("httpx").setLevel(logging.WARNING)
log = logging.getLogger("api")



@asynccontextmanager
async def lifespan(app: FastAPI):
    load_model()  # once, so the first question does not wait for it
    yield


app = FastAPI(title="Documents API", lifespan=lifespan)
app.include_router(sessions.router)
app.include_router(documents.router)
app.include_router(chat.router)
# Added first, so it sits inside the logging and CORS layers
app.add_middleware(BodyLimit, max_file_bytes=get_settings().max_file_bytes)


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """One log line per request. Never the headers, the query or the body."""
    request_id = uuid.uuid4().hex[:12]
    started = time.monotonic()
    try:
        response = await call_next(request)
    except Exception as error:
        # Only where it happened: an exception message can quote user data
        log.error(
            "request %s: %s\n%s",
            request_id,
            type(error).__name__,
            "".join(traceback.format_tb(error.__traceback__)).rstrip(),
        )
        response = error_response(500, "INTERNAL_ERROR", "Something went wrong.")
    response.headers["X-Request-ID"] = request_id
    log.info(
        "%s %s %s %.0fms %s",
        request.method,
        request.url.path,
        response.status_code,
        (time.monotonic() - started) * 1000,
        request_id,
    )
    return response


# Added last, so it wraps everything and error responses get its headers too
app.add_middleware(
    CORSMiddleware,
    allow_origins=[get_settings().allowed_origin],
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Authorization", "Content-Type"],
)


@app.exception_handler(ApiError)
def handle_api_error(request: Request, error: ApiError):
    return error_response(error.status, error.code, error.message)


@app.exception_handler(AIError)
def handle_ai_error(request: Request, error: AIError):
    if isinstance(error, OwnKeyError):
        # Not 401: the website would take that as being signed out
        return error_response(400, "MODEL_ERROR", str(error))
    if isinstance(error, AIBusy):
        return error_response(429, "AI_BUSY", "The AI service is busy. Please try again soon.")
    return error_response(502, "AI_ERROR", "The AI service could not answer. Please try again.")


@app.exception_handler(RequestValidationError)
def handle_invalid_request(request: Request, error: RequestValidationError):
    # Name the fields, but never echo what was sent
    # Broken JSON is located by a character position, so take the last name
    fields = sorted({[p for p in e["loc"] if isinstance(p, str)][-1] for e in error.errors()})
    return error_response(400, "INVALID_REQUEST", f"Invalid value for: {', '.join(fields)}.")


@app.exception_handler(HTTPException)
def handle_http_error(request: Request, error: HTTPException):
    if error.status_code == 413:
        too_big = too_large(get_settings().max_file_bytes)
        return error_response(too_big.status, too_big.code, too_big.message)
    code = "NOT_FOUND" if error.status_code == 404 else "INVALID_REQUEST"
    return error_response(error.status_code, code, f"{error.detail}.", error.headers)


@app.get("/health")
def health() -> Health:
    return Health(status="ok")


@app.get("/api/me")
def me(
    user: CurrentUser = Depends(current_user), settings: Settings = Depends(get_settings)
) -> Me:
    # The database rules limit the count to this user's own documents
    documents = user.client.table("documents").select("id", count="exact", head=True).execute()
    return Me(
        id=user.id,
        email=user.email,
        usage=Usage(documents=documents.count or 0, questions_today=questions.total(user.id)),
        limits=Limits(
            documents=settings.max_documents,
            questions_per_minute=settings.questions_per_minute,
            questions_per_day=settings.questions_per_day,
            uploads_per_minute=settings.uploads_per_minute,
        ),
    )
