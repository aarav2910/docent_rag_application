import io
import uuid
import zipfile

import pytest

from api.body_limit import FORM_OVERHEAD
from api.config import get_settings
from api.tests.conftest import signed_in

A, B = signed_in("user-a"), signed_in("user-b")
MB = 1024 * 1024


def docx(*names):
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name in names:
            archive.writestr(name, "<x/>")
    return buffer.getvalue()


@pytest.fixture
def session(project):
    return project.add("sessions", "user-a", title="s")


def upload(web, session, name, data, headers=A):
    url = f"/api/sessions/{session['id']}/documents"
    return web.post(url, headers=headers, files={"file": (name, data)})


def check_error(response, status, code):
    assert response.status_code == status, response.text
    assert response.json()["error"]["code"] == code


@pytest.mark.parametrize(
    "name,data,content_type",
    [
        ("a.pdf", b"%PDF-1.7 ...", "application/pdf"),
        ("late.PDF", b"x" * 500 + b"%PDF-1.7", "application/pdf"),
        ("a.docx", docx("word/document.xml"), "officedocument"),
        ("a.txt", "caf\u00e9".encode(), "text/plain"),
        ("a.md", b"# Title", "text/markdown"),
    ],
)
def test_upload_stores_the_file_and_the_row(project, web, session, name, data, content_type):
    response = upload(web, session, name, data)

    assert response.status_code == 202
    body = response.json()
    assert body == {"id": body["id"], "file_name": name, "status": "uploaded"}
    stored, options = project.uploads[f"user-a/{body['id']}"]
    assert stored == data and content_type in options["content-type"]
    assert project.tables["documents"][0]["session_id"] == session["id"]


@pytest.mark.parametrize(
    "name,data,status,code",
    [
        ("a.exe", b"MZ", 415, "UNSUPPORTED_FILE"),
        ("noextension", b"text", 415, "UNSUPPORTED_FILE"),
        ("renamed.pdf", b"MZ\x90\x00 program", 415, "UNSUPPORTED_FILE"),
        ("late.pdf", b"x" * 2000 + b"%PDF-1.7", 415, "UNSUPPORTED_FILE"),
        ("renamed.docx", b"MZ program", 415, "UNSUPPORTED_FILE"),
        ("other.docx", docx("xl/workbook.xml"), 415, "UNSUPPORTED_FILE"),
        ("latin.txt", b"caf\xe9", 415, "UNSUPPORTED_FILE"),
        ("empty.pdf", b"", 400, "EMPTY_FILE"),
        ("n" * 300 + ".txt", b"x", 400, "INVALID_REQUEST"),
    ],
)
def test_upload_rejects_bad_files(project, web, session, name, data, status, code):
    check_error(upload(web, session, name, data), status, code)
    assert project.files == set() and project.tables["documents"] == []


def test_folders_are_removed_from_the_name(project, web, session):
    assert upload(web, session, "../../secret.txt", b"x").json()["file_name"] == "secret.txt"


def test_size_limit(project, web, session):
    limit = get_settings().max_file_bytes
    assert limit == 20 * MB

    assert upload(web, session, "full.txt", b"a" * limit).status_code == 202
    check_error(upload(web, session, "over.txt", b"a" * (limit + 1)), 413, "FILE_TOO_LARGE")
    huge = b"a" * (limit + FORM_OVERHEAD + 1)
    check_error(upload(web, session, "huge.txt", huge), 413, "FILE_TOO_LARGE")
    assert len(project.files) == 1


def test_reading_stops_at_the_limit_without_a_declared_size(project, web, session):
    def endless():
        yield b'--x\r\nContent-Disposition: form-data; name="file"; filename="a.txt"\r\n\r\n'
        for _ in range(100):
            yield b"a" * MB

    response = web.post(
        f"/api/sessions/{session['id']}/documents",
        headers={"Content-Type": "multipart/form-data; boundary=x"},
        content=endless(),
    )

    check_error(response, 413, "FILE_TOO_LARGE")


def test_missing_file(project, web, session):
    response = web.post(f"/api/sessions/{session['id']}/documents", headers=A)

    check_error(response, 400, "INVALID_REQUEST")


def test_document_limit(project, web, session):
    for _ in range(30):
        project.add("documents", "user-a", session_id=session["id"])

    check_error(upload(web, session, "a.txt", b"x"), 429, "DOCUMENT_LIMIT")
    assert project.files == set()


def test_no_upload_into_another_users_session(project, web, session):
    check_error(upload(web, session, "a.txt", b"x", headers=B), 404, "NOT_FOUND")
    assert project.files == set()


def test_the_file_is_deleted_if_adding_the_row_fails(project, web, session):
    project.insert_error = RuntimeError("insert refused")

    check_error(upload(web, session, "a.txt", b"x"), 500, "INTERNAL_ERROR")

    assert project.files == set()
    assert [kind for kind, _ in project.calls] == ["remove"]


def test_storage_failure_adds_no_row(project, web, session):
    project.storage_error = RuntimeError("down")

    check_error(upload(web, session, "a.txt", b"x"), 502, "STORAGE_ERROR")
    assert project.tables["documents"] == []


def test_list_and_detail(project, web, session):
    other = project.add("sessions", "user-a", title="other")
    for name in ("one.txt", "two.txt"):
        upload(web, session, name, b"x")
    upload(web, other, "elsewhere.txt", b"x")

    listed = web.get(f"/api/sessions/{session['id']}/documents", headers=A).json()
    paged = web.get(f"/api/sessions/{session['id']}/documents?offset=9", headers=A).json()
    detail = web.get(f"/api/documents/{listed['items'][0]['id']}", headers=A).json()

    assert [d["file_name"] for d in listed["items"]] == ["two.txt", "one.txt"]
    assert listed["total"] == 2 and paged == {"items": [], "total": 2}
    assert detail == listed["items"][0]
    assert set(detail) == {
        "id", "session_id", "file_name", "status", "chunk_count", "error", "created_at"
    }


def test_download_link(project, web, session):
    document = upload(web, session, "report.txt", b"x").json()

    response = web.get(f"/api/documents/{document['id']}/download", headers=A)

    assert response.json() == {
        "url": f"https://files.test/user-a/{document['id']}?t=60&download=report.txt",
        "expires_in": 60,
    }


def test_delete_removes_the_file_then_the_row(project, web, session):
    document = upload(web, session, "a.txt", b"x").json()

    response = web.delete(f"/api/documents/{document['id']}", headers=A)

    assert response.status_code == 204
    assert [kind for kind, _ in project.calls] == ["remove", "delete"]
    assert project.files == set() and project.tables["documents"] == []


def test_delete_keeps_the_row_if_the_file_cannot_be_removed(project, web, session):
    document = upload(web, session, "a.txt", b"x").json()
    project.storage_error = RuntimeError("down")

    check_error(web.delete(f"/api/documents/{document['id']}", headers=A), 502, "STORAGE_ERROR")
    assert len(project.tables["documents"]) == 1


@pytest.mark.parametrize(
    "method,suffix", [("get", ""), ("get", "/download"), ("delete", "")]
)
def test_another_users_document_is_not_found(project, web, session, method, suffix):
    document = upload(web, session, "a.txt", b"x").json()

    theirs = web.request(method, f"/api/documents/{document['id']}{suffix}", headers=B)
    missing = web.request(method, f"/api/documents/{uuid.uuid4()}{suffix}", headers=B)

    check_error(theirs, 404, "NOT_FOUND")
    assert theirs.json() == missing.json()
    assert len(project.files) == 1 and len(project.tables["documents"]) == 1
    assert web.get(f"/api/sessions/{session['id']}/documents", headers=B).status_code == 404


@pytest.mark.parametrize("status", ["ready", "failed"])
def test_ingest_again_queues_a_finished_document(project, web, session, status):
    row = project.add(
        "documents", "user-a", session_id=session["id"], file_name="a.txt",
        status=status, error="Old error.", chunk_count=None,
    )

    response = web.post(f"/api/documents/{row['id']}/ingest", headers=A)

    assert response.status_code == 202
    assert response.json() == {"id": row["id"], "file_name": "a.txt", "status": "uploaded"}
    assert row["error"] is None


@pytest.mark.parametrize("status", ["uploaded", "processing"])
def test_ingest_again_refuses_a_queued_document(project, web, session, status):
    row = project.add(
        "documents", "user-a", session_id=session["id"], file_name="a.txt", status=status
    )

    response = web.post(f"/api/documents/{row['id']}/ingest", headers=A)

    check_error(response, 409, "ALREADY_PROCESSING")
    assert row["status"] == status


def test_ingest_again_hides_other_users_documents(project, web, session):
    row = project.add(
        "documents", "user-a", session_id=session["id"], file_name="a.txt", status="ready"
    )

    check_error(web.post(f"/api/documents/{row['id']}/ingest", headers=B), 404, "NOT_FOUND")
    check_error(web.post(f"/api/documents/{uuid.uuid4()}/ingest", headers=B), 404, "NOT_FOUND")
    assert row["status"] == "ready"
