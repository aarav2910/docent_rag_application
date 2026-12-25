# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

Signed-in users upload documents to private Supabase storage; a Python worker parses, chunks and embeds them into pgvector. The specs are in `.claude/specs/`. Setup steps and env variables are in `README.md`.

## Commands

Website (run in `web/`):

```sh
npm run dev                          # http://localhost:5173
npm run build                        # type check, then build to web/dist
npm test                             # all Vitest tests
npx vitest run -t "keeps going"      # one test, by name
```

Backend (run everything from `backend/`; `api/` and `worker/` have their own `.venv`):

```sh
api/.venv/bin/uvicorn api.main:app --reload --no-access-log   # http://localhost:8000/docs
api/.venv/bin/python -m pytest                                # API and chat tests
worker/.venv/bin/python -m worker.ingest --once               # changes real data
worker/.venv/bin/python -m worker.check_search --document <id> "question"
worker/.venv/bin/python -m unittest discover -s worker -t .   # worker, parsing, chunking, embedding
worker/.venv/bin/python -m unittest worker.tests.test_db.DatabaseTest.test_claims_the_oldest_document_once
```

`backend/` holds three packages, imported by full name (`api.auth`, `rag.chunking`, `worker.db`):

- `api/`: FastAPI, with `routes/` and `tests/`. It acts as the signed-in user (publishable key plus their token, a new client per request), so it must never get the secret key or `DATABASE_URL`, and imports nothing from `worker/`.
- `rag/`: parsing, chunking, embedding, and for chat `answer.py`, memory, prompt and LLM call (spec `naive-rag.md`, which overrides `api.md` on memory). It imports nothing from `api/` or `worker/`; keep `rag/__init__.py` free of imports, since the worker does not install the API's packages.
- `worker/`: the queue (`db.py`), storage download and `ingest.py`.

The specs in `.claude/specs/` show the older layout (`worker/chunking.py`, `api/rag.py`).

No linter is configured.

## Architecture

The website uses the API in `backend/api/` (spec `.claude/specs/web_api.md`): sessions, documents and chat go through it, via `web/src/lib/api.ts`, and Supabase is used in the browser only for sign-in. The browser talks to Supabase with the publishable key, and `supabase/setup.sql` (row-level security, column grants, storage policies) is what controls access. The worker uses the secret key, and a direct Postgres connection (`DATABASE_URL`), both of which bypass all of it.

- **Do not rewrite `supabase/setup.sql`.** The spec says it was provided by the developer. It is run once in the Supabase SQL Editor and is not re-runnable. The same goes for `supabase/ingestion.sql`.
- **Column grants limit client writes.** `authenticated` may insert only `title` into `sessions`, and only `id`, `session_id` and `file_name` into `documents`. Sending any other column fails. `owner_id` and `status` come from database defaults, and users cannot change `status`.
- **Storage and rows are separate.** Files live in the private `documents` bucket at `{user_id}/{document_id}` with no extension; the original name is only in `documents.file_name`. Build paths from IDs, never from user input. Upload stores the file and then inserts the row, removing the file if the insert fails. Delete removes the file first and keeps the row if that fails.
- **`documents.status` is the handoff queue:** `uploaded` → `processing` → `ready` or `failed`. A claim is identified by `id` plus `attempts`; every later update must match both, so a deleted or retaken document is left alone.

The worker flow is `worker/ingest.py`: `db.claim` → `storage.download_document` → `doc_parsing.parse_document` → `chunking.chunk_document` → `embedding.embed` → `db.save` (one transaction). No database connection is held between claim and save. `error` is shown to users; logs keep only the first line of an exception, since later lines can quote document text. `BadFile` fails at once, anything else is retried.

In `web/`, Supabase calls live in `src/lib/` and UI in `src/pages/`. `App.tsx` holds the auth state and routing. "Session" means two things: the Supabase auth session in `App.tsx`, and a row in the `sessions` table (`lib/sessions.ts`) that groups documents.

## Gotchas

- The allowed types (`.pdf`, `.docx`, `.txt`, `.md`) and the 20 MB limit are repeated in `lib/documents.ts`, `backend/api/files.py`, `backend/worker/storage.py` (types only) and the bucket definition in `setup.sql`.
- The secret key belongs only in `backend/worker/.env`, never anywhere in `web/`. `web/dist` contains the text `sb_secret_` from the Supabase library itself, so to check for a leak search for the prefix followed by key characters.
- The allowed types are also in `backend/rag/doc_parsing.py` (`SUPPORTED`).
- `DATABASE_URL` belongs in `backend/worker/.env`. The root `.env` has one for a different project.
- Embeddings come from OpenAI: `EMBEDDING_MODEL` in `rag/embedding.py`, asked for 384 dimensions to match `vector(384)`. No prefix on questions or chunks. `rag/` is given the app's `OPENAI_API_KEY` by its caller (from `Settings` in the API, `db.openai_api_key()` in the worker), never a user's chat key.
- `TOKENIZER_MODEL` in `rag/chunking.py` (BGE) only counts tokens for chunk sizes; it is not the embedding model.
- Tests mock Supabase storage and use a throwaway local Postgres (`worker/tests/local_db.py`), so they do not exercise real uploads or the access rules.
