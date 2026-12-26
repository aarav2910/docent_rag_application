# Document upload

Signed-in users upload documents to private Supabase storage. A Python worker
extracts their text, splits it into chunks, creates embeddings and saves them in
the same Supabase project (Postgres with pgvector).

A document's status goes `uploaded` → `processing` → `ready` or `failed`.

## Setup

1. In the Supabase SQL Editor, run `supabase/setup.sql` once, then
   `supabase/ingestion.sql`, `api.sql`,
   `search.sql` and `hybrid_search.sql` once each, then `limits.sql` (safe to run
   again). The API needs it: without it, questions fail.
2. For local testing, turn off **Confirm email** under Authentication, Sign In /
   Providers. To keep it on, set the Site URL to `http://localhost:5173` under
   Authentication, URL Configuration.
3. Create the three env files. Git ignores them.

```
# web/.env.local
VITE_SUPABASE_URL=https://<project>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
VITE_API_URL=http://localhost:8000

# backend/worker/.env
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...
DATABASE_URL=postgresql://...   # Connect > Session pooler, port 5432
OPENAI_API_KEY=sk-...           # copy backend/worker/.env.example

# backend/api/.env (copy backend/api/.env.example)
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
ALLOWED_ORIGIN=http://localhost:5173
LLM_API_KEY=...
OPENAI_API_KEY=sk-...
```

`OPENAI_API_KEY` is the app's own key and pays for embeddings. Put it in both
`backend` files. A key that a user adds in the website is used for chat only.

The secret key and the database URL ignore all access rules. Keep them out of
`web/`, out of any variable starting with `VITE_`, out of logs and out of Git.
In the database URL, encode special characters in the password (`@` is `%40`).

## Layout

```
web/              React website
backend/api/      FastAPI service and its routes
backend/rag/      parsing, chunking, embedding, search, prompt and LLM call
backend/worker/   processes uploaded documents
supabase/         database setup
```

`rag/` imports nothing from `api/` or `worker/`; both of them use it.

## Install

Needs Node.js and Python 3.11 or newer. The API and the worker each have their
own virtualenv.

```sh
cd web && npm install

cd backend
python3 -m venv api/.venv    && api/.venv/bin/pip install -r api/requirements.txt
python3 -m venv worker/.venv && worker/.venv/bin/pip install -r worker/requirements.txt
```

## Running everything

Three programs, each in its own terminal. Python commands run from `backend/`.

```sh
cd backend && api/.venv/bin/uvicorn api.main:app --reload --no-access-log  # http://localhost:8000/docs
cd backend && worker/.venv/bin/python -m worker.ingest                     # processes uploads
cd web     && npm run dev                                                  # http://localhost:5173
```

The website needs the API, and documents stay `uploaded` until the worker runs.

## Worker

```sh
worker/.venv/bin/python -m worker.ingest          # keep running; checks every 5 seconds
worker/.venv/bin/python -m worker.ingest --once   # process everything waiting, then stop
worker/.venv/bin/python -m worker.check_search --document <id> "How many sick days do I get?"
worker/.venv/bin/python -m rag.chunking <file>    # show the chunks of a local file
worker/.venv/bin/python -m rag.doc_parsing <file> # save a parsed local file to rag/parsed/
worker/.venv/bin/python -m worker.storage         # download waiting files
```

The first run downloads the parsing models and the tokenizer. Ctrl+C finishes the current document, then
stops. Run only one worker per computer: at startup it deletes the temporary
downloads a killed worker left behind.

A damaged, protected or empty file is marked `failed` at once. Other errors are
retried, up to 3 attempts. If the worker is killed, its document becomes
available again after 60 minutes.

## API

The website uses it for sessions, documents and chat. A user can also pick
ChatGPT, Gemini or Claude under **Model** in the sidebar and use their own API
key. The key stays in their browser, is sent with each question and is not stored
or logged by the API, and these questions do not count toward the free ones. Each user can keep 30
documents and, counted in memory, send 20 uploads and 5 questions a minute and
30 questions in 24 hours. For Supabase it takes the publishable key only, never
the secret key or `DATABASE_URL`.

## How a question is answered

1. A follow-up such as "What about interns?" is first rewritten by the LLM so
   that it makes sense alone. If that fails, it is searched together with the
   previous question.
2. The session's chunks are searched by meaning and by words, the two lists are
   merged, and the best 5 go to the LLM. Each chunk's search text starts with its
   file name. Documents processed before that was added need uploading again.
3. The website shows the answer as it is written, through
   `POST /api/sessions/{session_id}/chat/stream` (one JSON object per line:
   `delta`, then `done` or `error`). The answer is saved only when complete.
   `/chat` still returns it in one piece.

## Embeddings

Chunks and questions are embedded with OpenAI's `text-embedding-3-small` at 384
dimensions, so **document text and questions are sent to OpenAI**. Vectors from
different models cannot be compared: after changing the model, delete documents
and upload them again (`documents.embedding_model` records which one was used).

## Evaluation

`backend/eval/` scores the app's own chunking, search, prompt and LLM call on
[Open RAG Benchmark](https://huggingface.co/datasets/vectara/open_ragbench) by
Vectara (CC-BY-NC-4.0, so non-commercial use only). 100 papers with questions and
150 others are searched together, in a local database. Supabase is never used.
Only text extraction differs: pypdf instead of Docling.

Run from `backend/`. Put `OPENAI_API_KEY` in `eval/.env` (copy `.env.example`,
and never put the key in that file).

```sh
python3 -m venv eval/.venv && eval/.venv/bin/pip install -r eval/requirements.txt
eval/.venv/bin/python -m eval.dataset   # downloads 250 PDFs from arXiv, 12+ minutes
eval/.venv/bin/python -m eval.load      # asks before embedding, about $0.12
eval/.venv/bin/python -m eval.run --name baseline        # 50 questions
eval/.venv/bin/python -m eval.run --name baseline --all  # every question, asks first
```

- `--limit 200` takes the 50 and 150 more. `--resume` goes on with a stopped run;
  give it the same `--all` or `--limit`.
- Only text questions are asked (459); change `QUESTION_SOURCES` in
  `eval/config.py` for figures and tables, which pypdf reads badly or not at all.
- Each run writes `eval/results/<date-time>_<name>/` with `results.csv` and
  `summary.json`, and a line in `eval/results/summary.csv`.
- After changing chunking or embeddings, run `eval.load --reload` first.
- `eval.rejudge <run.json>` judges context recall again, and
  `eval.report <run.json> --name <name>` rewrites results from saved answers.
  Both take the `run_<name>.json` files in `eval/data/`.
- Tests: `eval/.venv/bin/python -m unittest discover -s eval -t .`

## Limits and moderation

`supabase/limits.sql` enforces these in the database, so they hold for someone
who skips the API and calls Supabase with their own sign-in: 30 documents and 30
files each, 60 uploads and 10 "process again" in 24 hours, and the question
limits, which survive API restarts. Only the upload pace per minute is in memory.

Questions and document text are checked with OpenAI's free moderation
(`rag/moderation.py` lists what is refused). Model answers are not checked.

## Before opening the site to the public

In Supabase, under Authentication:

- Turn **Confirm email** on, or one person can make any number of accounts.
- Set up your own SMTP. The built-in email is for testing and will not reach
  strangers, so confirmation and password reset would not arrive.
- Set the **Site URL**, and add `<site>/reset-password` to the redirect URLs.
- Turn on CAPTCHA protection (the website then needs its widget).

Also set a spending limit for your OpenAI and LLM accounts: the limits above are
per user, and nothing caps the number of users.
