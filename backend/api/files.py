"""Check an uploaded file before it is stored."""

import io
import zipfile
from pathlib import PurePosixPath

from api.errors import ApiError

CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".txt": "text/plain",
    ".md": "text/markdown",
}
MAX_NAME_LENGTH = 255


def too_large(max_bytes: int) -> ApiError:
    megabytes = max_bytes // (1024 * 1024)
    return ApiError(413, "FILE_TOO_LARGE", f"Files can be up to {megabytes} MB.")


def clean_name(file_name: str) -> str:
    """The name without any folders. It is only ever shown, never used in a path."""
    name = file_name.replace("\\", "/").rsplit("/", 1)[-1].replace("\x00", "").strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise ApiError(400, "INVALID_REQUEST", "The file name is missing or too long.")
    return name


def unsupported() -> ApiError:
    return ApiError(415, "UNSUPPORTED_FILE", "Only PDF, DOCX, TXT and MD files are allowed.")


def _looks_right(extension: str, data: bytes) -> bool:
    if extension == ".pdf":
        return b"%PDF-" in data[:1024]
    if extension == ".docx":
        try:
            with zipfile.ZipFile(io.BytesIO(data)) as archive:
                return "word/document.xml" in archive.namelist()
        except Exception:  # a damaged ZIP fails in several ways
            return False
    try:
        data.decode("utf-8")
    except UnicodeDecodeError:
        return False
    return True


def read_checked(file_name: str, stream, max_bytes: int) -> tuple[str, bytes]:
    """Return (content type, data), or raise the error to show."""
    extension = PurePosixPath(file_name).suffix.lower()
    if extension not in CONTENT_TYPES:
        raise unsupported()
    data = stream.read(max_bytes + 1)  # one extra byte shows that it is too big
    if not data:
        raise ApiError(400, "EMPTY_FILE", "The file is empty.")
    if len(data) > max_bytes:
        raise too_large(max_bytes)
    if not _looks_right(extension, data):
        raise unsupported()
    return CONTENT_TYPES[extension], data
