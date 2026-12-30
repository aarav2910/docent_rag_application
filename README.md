# Docent

Upload documents, then ask questions about them. Answers are written from your
own files, with citations that show the passage each fact came from.

**Live:** https://adv-rag-six.vercel.app

- PDF, Word, text and Markdown files, up to 20 MB each (scanned PDFs are refused)
- Documents grouped into sessions, each with its own chat history
- Search by meaning and by words
- Follow-up questions ("What about interns?") understood from earlier ones
- Answers shown as they are written
- A free model by default, or your own ChatGPT, Gemini or Claude key
- Each user sees only their own files, enforced by the database

## How it works

```
upload -> Supabase Storage -> worker: parse, chunk, moderate, embed -> pgvector

question -> moderate -> rewrite a follow-up -> search (meaning + words)
         -> best 5 chunks -> LLM -> answer with citations
```

| Part | Built with |
| --- | --- |
| Website | React, TypeScript, Vite |
| API | FastAPI |
| Worker | Python, pypdfium2, python-docx |
| Database, sign-in, files | Supabase (Postgres with pgvector) |
| Embeddings | OpenAI `text-embedding-3-small`, 384 dimensions |
| Answers | Groq `openai/gpt-oss-20b` by default, set by `LLM_MODEL` |

**Document text and questions are sent to OpenAI** for embedding and moderation.
The passages used for an answer also go to whichever model writes it.

## Setup

You need Node.js, Python 3.11 or newer, a Supabase project, an OpenAI API key
with billing set up, and a key for the answering model (Groq by default).

### 1. Database

In the Supabase SQL Editor, run these files from `supabase/`, in order:

1. `setup.sql` (once)
2. `ingestion.sql` (once)
3. `api.sql` (once)
4. `search.sql` (once)
5. `hybrid_search.sql`
6. `limits.sql`
7. `account.sql`

The last three are safe to run again. The API needs `limits.sql`: without it,
questions fail. Without `account.sql`, deleting an account removes the files and
then fails.

Then, under **Authentication, Sign In / Providers**, turn off **Confirm email**.
Keeping it on requires your own SMTP server.

### 2. Environment files

Git ignores all three.

```
# web/.env.local
VITE_SUPABASE_URL=https://<project>.supabase.co
VITE_SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
VITE_API_URL=http://localhost:8000

# backend/api/.env      (copy backend/api/.env.example)
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_PUBLISHABLE_KEY=sb_publishable_...
ALLOWED_ORIGIN=http://localhost:5173
LLM_API_KEY=...
OPENAI_API_KEY=sk-...

# backend/worker/.env   (copy backend/worker/.env.example)
SUPABASE_URL=https://<project>.supabase.co
SUPABASE_SECRET_KEY=sb_secret_...
DATABASE_URL=postgresql://...      # Connect > Session pooler, port 5432
OPENAI_API_KEY=sk-...
```

The secret key and the database URL ignore all access rules. Keep them out of
`web/`, out of any variable starting with `VITE_`, out of logs and out of Git. In
the database URL, encode special characters in the password (`@` is `%40`).

Put real keys only in `.env` files, never in a `.env.example`.

### 3. Install

```sh
cd web && npm install

cd ../backend
python3 -m venv api/.venv    && api/.venv/bin/pip install -r api/requirements.txt
python3 -m venv worker/.venv && worker/.venv/bin/pip install -r worker/requirements.txt
```

## Running

Three programs, each in its own terminal:

```sh
cd backend && api/.venv/bin/uvicorn api.main:app --reload --no-access-log  # http://localhost:8000/docs
cd backend && worker/.venv/bin/python -m worker.ingest                     # processes uploads
cd web     && npm run dev                                                  # http://localhost:5173
```

Open http://localhost:5173, create an account, make a session and upload a
document. Ask once its status is `ready`.

## Project layout

```
web/              React website
backend/api/      FastAPI service
backend/rag/      parsing, chunking, embedding, search, prompt, LLM, moderation
backend/worker/   processes uploaded documents
backend/eval/     measures how good the answers are
supabase/         database setup
```

`rag/` imports nothing from `api/` or `worker/`; both of them use it. The API
acts as the signed-in user and never holds the secret key or `DATABASE_URL`.

## The worker

A document's status goes `uploaded` → `processing` → `ready` or `failed`.

Run these from `backend/`:

```sh
worker/.venv/bin/python -m worker.ingest          # keep running; checks every 5 seconds
worker/.venv/bin/python -m worker.ingest --once   # process everything waiting, then stop
worker/.venv/bin/python -m worker.check_search --document <id> "How many sick days do I get?"
worker/.venv/bin/python -m rag.simple_chunking <file>  # show the chunks of a local file
worker/.venv/bin/python -m worker.web             # the worker as a web service, as online
worker/.venv/bin/python -m worker.storage         # download waiting files
```

Ctrl+C finishes the current document, then stops. Run only one worker per computer: at startup it
deletes the temporary downloads a killed worker left behind.

A damaged, protected, empty or refused file is marked `failed` at once. Other
errors are retried, up to 3 attempts. If the worker is killed, its document
becomes available again after 15 minutes.

### How documents are read

PDFs are read page by page with `pypdfium2`, Word files with `python-docx`, and
Markdown and text files as they are (`rag/simple_parsing.py`). Chunks are whole
lines up to 1,600 characters, repeating up to 200 from the chunk before; a
heading starts a new chunk (`rag/simple_chunking.py`). Headings are taken from
Word and Markdown files only.

There is no OCR. A PDF with no text at all is refused, and in a PDF that mixes
scanned and text pages the scanned ones are skipped.

The earlier Docling reader and chunker (`rag/doc_parsing.py`, `rag/chunking.py`,
`worker/requirements-docling.txt`) are kept but unused. They need far more memory.

### Online

The worker runs as a second free web service on Render, so no computer of yours
has to stay on:

| Setting | Value |
| --- | --- |
| Root directory | `backend` |
| Build command | `pip install -r worker/requirements.txt` |
| Start command | `python -m worker.web` |
| Health check path | `/health` |

It needs `PYTHON_VERSION`, `SUPABASE_URL`, `SUPABASE_SECRET_KEY`, `DATABASE_URL`
and `OPENAI_API_KEY`. Set `WORKER_URL` on the API to the worker's address, with no
`/` at the end. When the website lists a waiting or processing document,
the API calls `POST /wake`, at most once a minute.

- Free services sleep when unused, so the first document after a break takes
  longer. The API and worker share 750 free hours a month; add no uptime monitor.
- A document interrupted by a restart stays `processing` for 15 minutes. The next
  wake after that, for example from an open page, takes it again.

Vectors from different embedding models cannot be compared. After changing the
model, delete documents and upload them again
(`documents.embedding_model` records which one was used).

## API

Every endpoint under `/api` takes the user's Supabase access token. The full list
is at http://localhost:8000/docs.

| Endpoint | Does |
| --- | --- |
| `GET /api/me` | the user, their usage and limits |
| `DELETE /api/me` | delete the account, files and all data |
| `/api/sessions` | create, list, rename and delete sessions |
| `/api/sessions/{id}/documents` | upload and list documents |
| `/api/documents/{id}` | show, download, process again, delete |
| `POST /api/sessions/{id}/chat` | answer in one piece |
| `POST /api/sessions/{id}/chat/stream` | answer as it is written |
| `GET /api/sessions/{id}/messages` | chat history |

The stream sends one JSON object per line: `delta`, then `done` or `error`. The
answer is saved only when complete.

## Limits and moderation

| Per user | Limit |
| --- | --- |
| Documents, and files | 30 each |
| Uploads | 20 a minute, 60 in 24 hours |
| Process again | 10 in 24 hours |
| Questions with the free model | 5 a minute, 30 in 24 hours |
| Questions with your own key | 5 a minute, 2000 in 24 hours |

`supabase/limits.sql` enforces these in the database, so they also hold for
someone who skips the API and calls Supabase with their own sign-in. The one
exception is the 20 uploads a minute, which the API counts in memory.

A key that a user adds under **Model** stays in their browser, is sent with each
question and is not stored or logged by the API. It is used to write the answer,
never for embeddings.

Questions and document text are checked with OpenAI's free moderation
(`rag/moderation.py` lists what is refused). Model answers are not checked.

## Evaluation

`backend/eval/` runs the app's own reading, chunking, search, prompt and LLM call on
[Open RAG Benchmark](https://huggingface.co/datasets/vectara/open_ragbench) by
Vectara (CC-BY-NC-4.0, so non-commercial use only). 100 arXiv papers with
questions and 150 without are searched together, in a local database. Supabase is
never used.

### Results

200 text questions, answered by `gpt-4.1-mini`, judged by `gpt-6-luna`. The
Docling-free reading and chunking is what the app uses now:

| Measure | Now | Earlier chunking |
| --- | --- | --- |
| Right paper among the 5 chunks | 100% | 99% |
| Correctness | 0.89 | 0.90 |
| Context recall | 0.93 | 0.94 |
| Answer time, median / 95th percentile | 3.1s / 5.8s | not compared |
| Cost per answer | about $0.001 | about $0.001 |

What these do not show:

- Scores are an LLM's judgement, and vary a little between runs.
- Only questions answered by text are asked, not figures or tables.
- The papers are PDFs, so Word and Markdown reading is not measured.
- The answering model is not the app's default.
- Almost every yes/no question expects "Yes", so wrongly agreeing would go
  unnoticed.

### Running it

From `backend/`, with `OPENAI_API_KEY` in `eval/.env` (copy `eval/.env.example`):

```sh
python3 -m venv eval/.venv && eval/.venv/bin/pip install -r eval/requirements.txt
eval/.venv/bin/python -m eval.dataset   # downloads 250 PDFs from arXiv, 12+ minutes
eval/.venv/bin/python -m eval.load      # asks before embedding, about $0.13
eval/.venv/bin/python -m eval.run --name baseline        # 50 questions
eval/.venv/bin/python -m eval.run --name baseline --all  # every question, asks first
```

- `--limit 200` takes the 50 and 150 more. `--resume` goes on with a stopped run;
  give it the same `--all` or `--limit`.
- Change `QUESTION_SOURCES` in `eval/config.py` to include figures and tables.
- Each run writes `eval/results/<date-time>_<name>/` with `results.csv` and
  `summary.json`, and a line in `eval/results/summary.csv`.
- After changing chunking or embeddings, run `eval.load --reload` first.
- `eval.rejudge <run.json>` judges context recall again, and
  `eval.report <run.json> --name <name>` rewrites results from saved answers.
  Both take the `run_<name>.json` files in `eval/data/`.

## Tests

Only the evaluation has tests:

```sh
cd backend && eval/.venv/bin/python -m unittest discover -s eval -t .
```

The website, API and worker have none, so check changes to them by running the
app.

## Before opening the site to the public

- **Set a spending limit** on your OpenAI and LLM accounts. The limits above are
  per user, and nothing caps the number of users.
- **Accounts are unverified.** Without email confirmation, one person can make any
  number of them. CAPTCHA protection in Supabase helps, and needs its widget added
  to the website.
- **There is no password reset.** A forgotten password cannot be recovered in the
  app.
- Both need your own SMTP server to fix.
