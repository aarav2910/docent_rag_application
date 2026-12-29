# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Signed-in users upload documents to private Supabase storage; a Python worker reads, chunks and embeds them into pgvector. The specs are in `.claude/specs/`. Setup steps and env variables are in `README.md`.

## Commands

Website (run in `web/`):

```sh
npm run dev                          # http://localhost:5173
npm run build                        # type check, then build to web/dist
```

Backend (run everything from `backend/`; `api/` and `worker/` have their own `.venv`):

```sh
api/.venv/bin/uvicorn api.main:app --reload --no-access-log   # http://localhost:8000/docs
worker/.venv/bin/python -m worker.ingest --once               # changes real data
worker/.venv/bin/python -m worker.web                         # as online; changes real data
worker/.venv/bin/python -m worker.check_search --document <id> "question"
eval/.venv/bin/python -m unittest discover -s eval -t .       # the only tests
```

`backend/` holds three packages, imported by full name (`api.auth`, `rag.simple_chunking`, `worker.db`):

- `api/`: FastAPI, with `routes/`. It acts as the signed-in user (publishable key plus their token, a new client per request), so it must never get the secret key or `DATABASE_URL`, and imports nothing from `worker/`.
- `rag/`: reading (`simple_parsing.py`), chunking (`simple_chunking.py`), embedding, and for chat `answer.py`, memory, prompt and LLM call (spec `naive-rag.md`, which overrides `api.md` on memory). It imports nothing from `api/` or `worker/`; keep `rag/__init__.py` free of imports, since the worker does not install the API's packages.
- `worker/`: the queue (`db.py`), storage download, `ingest.py`, and `web.py`, the small web service Render runs. The API wakes it through `api/wake.py` when `WORKER_URL` is set.

`rag/doc_parsing.py`, `rag/chunking.py` and `worker/requirements-docling.txt` are the old Docling path: kept on purpose, unused. The worker must not import anything that needs Docling, PyTorch or Transformers, since it runs in 512 MB.

The specs in `.claude/specs/` show the older layout (`worker/chunking.py`, `api/rag.py`).

No linter is configured.

## Architecture

The website uses the API in `backend/api/` (spec `.claude/specs/web_api.md`): sessions, documents and chat go through it, via `web/src/lib/api.ts`, and Supabase is used in the browser only for sign-in. The browser talks to Supabase with the publishable key, and `supabase/setup.sql` (row-level security, column grants, storage policies) is what controls access. The worker uses the secret key, and a direct Postgres connection (`DATABASE_URL`), both of which bypass all of it.

- **Do not rewrite `supabase/setup.sql`.** The spec says it was provided by the developer. It is run once in the Supabase SQL Editor and is not re-runnable. The same goes for `supabase/ingestion.sql`.
- **Column grants limit client writes.** `authenticated` may insert only `title` into `sessions`, and only `id`, `session_id` and `file_name` into `documents`. Sending any other column fails. `owner_id` and `status` come from database defaults, and users cannot change `status`.
- **Limits that matter are in the database** (`supabase/limits.sql`): users can write to Supabase directly, so a check only in the API can be skipped.
- **Storage and rows are separate.** Files live in the private `documents` bucket at `{user_id}/{document_id}` with no extension; the original name is only in `documents.file_name`. Build paths from IDs, never from user input. Upload stores the file and then inserts the row, removing the file if the insert fails. Delete removes the file first and keeps the row if that fails.
- **`documents.status` is the handoff queue:** `uploaded` → `processing` → `ready` or `failed`. A claim is identified by `id` plus `attempts`; every later update must match both, so a deleted or retaken document is left alone.

The worker flow is `worker/ingest.py`: `db.claim` → `storage.download_document` → `simple_parsing.read_lines` → `simple_chunking.chunk_lines` → `moderation.is_blocked` → `embedding.embed` → `db.save` (one transaction). No database connection is held between claim and save. `error` is shown to users; logs keep only the first line of an exception, since later lines can quote document text. `BadFile` fails at once, anything else is retried.

In `web/`, Supabase calls live in `src/lib/` and UI in `src/pages/`. `App.tsx` holds the auth state and routing. "Session" means two things: the Supabase auth session in `App.tsx`, and a row in the `sessions` table (`lib/sessions.ts`) that groups documents.

## Gotchas

- The allowed types (`.pdf`, `.docx`, `.txt`, `.md`) and the 20 MB limit are repeated in `lib/documents.ts`, `backend/api/files.py`, `backend/worker/storage.py` (types only) and the bucket definition in `setup.sql`.
- The secret key belongs only in `backend/worker/.env`, never anywhere in `web/`. `web/dist` contains the text `sb_secret_` from the Supabase library itself, so to check for a leak search for the prefix followed by key characters.
- The allowed types are also in `backend/rag/simple_parsing.py` (`read_lines`). Scanned PDFs are refused: there is no OCR.
- `DATABASE_URL` belongs in `backend/worker/.env`. The root `.env` has one for a different project.
- Embeddings come from OpenAI: `EMBEDDING_MODEL` in `rag/embedding.py`, asked for 384 dimensions to match `vector(384)`. No prefix on questions or chunks. `rag/` is given the app's `OPENAI_API_KEY` by its caller (from `Settings` in the API, `db.openai_api_key()` in the worker), never a user's chat key.
- Chunk sizes are in characters (`MAX_CHARS`, `OVERLAP_CHARS` in `rag/simple_chunking.py`). After changing them, rerun the evaluation.
- Only `backend/eval/` has tests. The website, API and worker have none, so check changes to them by running the app.
