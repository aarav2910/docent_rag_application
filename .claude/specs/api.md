# Spec: API

## Goal

One FastAPI service that the website uses for everything after sign-in:
sessions, uploads, documents, ingestion and chat.

## Depends on

- SQL already run in Supabase: `supabase_setup.sql`, `ingestion.sql`,
  `search.sql`, plus the new `api.sql`
- `document-ingestion.md`: the worker that processes documents
- `naive-rag.md`: search, prompt, LLM and citation rules

**Changes to `naive-rag.md`:** `POST /ask` becomes
`POST /api/sessions/{session_id}/chat`, and answers are now saved. Everything
else in that spec still applies, including: each question is answered on its
own, without earlier messages.

## Out of scope

Sign-up and sign-in (the website does this with Supabase), streaming answers,
follow-up questions, sharing, admin pages.

## Main rules

1. **The API never processes documents.** It saves the file and returns. The
   worker does the slow work.
2. **The API acts as the user.** It passes the user's token to Supabase, so the
   database rules apply. It must not have the Supabase secret key or
   `DATABASE_URL`.
3. **Something that belongs to another user looks like it does not exist:** 404,
   never 403.

## Endpoints

All need `Authorization: Bearer <access token>`, except `/health`.

| Method | Path                           | Purpose                                 | Success |
| ------ | ------------------------------ | --------------------------------------- | ------- |
| GET    | `/health`                      | Is the API running                      | 200     |
| GET    | `/api/me`                      | Current user, usage and limits          | 200     |
| POST   | `/api/sessions`                | Create a session                        | 201     |
| GET    | `/api/sessions`                | List sessions                           | 200     |
| PATCH  | `/api/sessions/{id}`           | Rename                                  | 200     |
| DELETE | `/api/sessions/{id}`           | Delete with its files, chunks, messages | 204     |
| POST   | `/api/sessions/{id}/documents` | Upload one file                         | 202     |
| GET    | `/api/sessions/{id}/documents` | List documents with status              | 200     |
| GET    | `/api/documents/{id}`          | One document with status                | 200     |
| GET    | `/api/documents/{id}/download` | Temporary link to the original          | 200     |
| POST   | `/api/documents/{id}/ingest`   | Process again                           | 202     |
| DELETE | `/api/documents/{id}`          | Delete file, row and chunks             | 204     |
| POST   | `/api/sessions/{id}/chat`      | Ask a question                          | 200     |
| GET    | `/api/sessions/{id}/messages`  | Chat history                            | 200     |

Lists accept `limit` (default 50, maximum 100) and `offset`, and return
`{"items": [...], "total": 12}`.

## Details

### Upload

Multipart form with one `file`. The website sends one request per file, 3 at a
time, so each file succeeds or fails on its own.

1. Check that the session exists for this user.
2. Check the user's document limit.
3. Check the extension (`.pdf`, `.docx`, `.txt`, `.md`) and the size: over 0 and
   at most 20 MB. Stop reading once the limit is passed.
4. Check the contents: PDF starts with `%PDF-` within the first 1,024 bytes,
   DOCX is a ZIP containing `word/document.xml`, TXT and MD are valid UTF-8.
5. Save to `{user_id}/{document_id}` in the `documents` bucket.
6. Insert the row: `id`, `session_id`, `file_name`. If this fails, delete the
   file.

```json
{ "id": "uuid", "file_name": "handbook.pdf", "status": "uploaded" }
```

Ingestion starts by itself: the worker looks for `uploaded` rows.

### Document

```json
{
  "id": "uuid",
  "session_id": "uuid",
  "file_name": "handbook.pdf",
  "status": "ready",
  "chunk_count": 84,
  "error": null,
  "created_at": "2026-12-24T07:50:00Z"
}
```

### Ingest again

For failed documents, or after the chunking has changed. Call the database
function `requeue_document`. If it returns `false`: 404 when the document is not
visible to the user, otherwise 409 because it is already waiting or processing.
The document cannot be searched until it is `ready` again.

### Download

Return `{"url": "...", "expires_in": 60}`, a signed link that downloads the file
under its original name.

### Delete

Document: remove the file from storage, then delete the row. Chunks are deleted
automatically. If removing the file fails, keep the row and return 502.

Session: remove all its files first, then delete the session row. Its documents,
chunks and messages are deleted automatically.

### Chat

Request `{"question": "..."}`, 1 to 1,000 characters.

1. Check that the session exists for this user.
2. Check the question limit.
3. Search, build the prompt and call the LLM, as in `naive-rag.md`.
4. Save the question, answer and sources in `messages`.

```json
{
  "id": "uuid",
  "question": "How many sick days do I get?",
  "answer": "You get 10 sick days per year [1].",
  "sources": [
    {
      "number": 1,
      "document_id": "uuid",
      "file_name": "handbook.pdf",
      "heading": "Leave policy",
      "page_start": 12,
      "page_end": 12,
      "text": "..."
    }
  ],
  "created_at": "2026-12-24T08:00:00Z"
}
```

If saving fails, still return the answer with `"id": null`, and log the problem.
Do not save failed LLM calls.

## Errors

Every error has the same shape:

```json
{
  "error": { "code": "FILE_TOO_LARGE", "message": "Files can be up to 20 MB." }
}
```

| HTTP | Codes                                       |
| ---- | ------------------------------------------- |
| 400  | `INVALID_REQUEST`, `EMPTY_FILE`             |
| 401  | `NOT_SIGNED_IN`                             |
| 404  | `NOT_FOUND`                                 |
| 409  | `ALREADY_PROCESSING`                        |
| 413  | `FILE_TOO_LARGE`                            |
| 415  | `UNSUPPORTED_FILE`                          |
| 429  | `RATE_LIMITED`, `DOCUMENT_LIMIT`, `AI_BUSY` |
| 502  | `STORAGE_ERROR`, `AI_ERROR`                 |
| 500  | `INTERNAL_ERROR`                            |

Use this shape for FastAPI's own validation errors too. Never return stack
traces.

## Limits per user

| Limit     | Default                  |
| --------- | ------------------------ |
| Documents | 30                       |
| Questions | 5 per minute, 30 per day |
| Uploads   | 20 per minute            |

Count documents in the database. Count questions and uploads in memory, which
is enough for one API process; the counts reset when it restarts. Keep all
values in settings.

## Supabase client

Create a new client for every request:

```python
create_client(
    settings.supabase_url,
    settings.supabase_publishable_key,
    options=ClientOptions(
        headers={"Authorization": f"Bearer {token}"},
        persist_session=False,
        auto_refresh_token=False,
    ),
)
```

- Do not use `client.postgrest.auth(token)`. It does not pass the user to
  storage, so uploads are rejected.
- Never share a client between requests, because it carries a user's token.
- Check the token once per request with `auth.get_user(token)`.

## Code layout

```
supabase/api.sql       messages table, requeue_document (already written)
api/main.py            app, CORS, error handling
api/config.py          settings from .env
api/auth.py            current user and client for each request
api/schemas.py         request and response models
api/limits.py
api/rag.py             from naive-rag.md
api/routes/            sessions.py, documents.py, chat.py
api/tests/
```

- Write endpoints with `def`, not `async def`. The Supabase client, the
  embedding model and the LLM client block, and would freeze other requests.
- Allow CORS only for `ALLOWED_ORIGIN`.
- Log method, path, status, duration and a request ID. Never log tokens,
  questions or document text.

## Tests

**Automatic (fake Supabase and LLM):**

- [ ] Every `/api` endpoint gives 401 without a token
- [ ] Every error has the standard shape, including validation errors
- [ ] Upload rejects: wrong extension, `.exe` renamed to `.pdf`, empty, too big
- [ ] If adding the row fails, the uploaded file is deleted
- [ ] Ingest gives 202, 409 and 404 in the right cases
- [ ] Deleting a session removes its files first
- [ ] Limits give 429
- [ ] Two requests from different users never share a client

**By hand, on the real project with users A and B:**

- [ ] At `/docs`: create a session, upload, wait for `ready`, chat, see history
- [ ] B gets 404 for A's session, document, download, ingest and delete
- [ ] A 20 MB upload does not delay `/health`
- [ ] After deleting a session, its files are gone from storage

## Build order

Stop after each step so it can be checked.

1. App, settings, sign-in check, errors, `/health`, `/api/me`
2. Sessions
3. Upload, list, detail, download, delete
4. Ingest again
5. Chat and messages
6. Limits
