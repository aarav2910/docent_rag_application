# Spec: Document upload

## Goal

A signed-in user uploads documents from the website into private Supabase
storage. A Python worker can later fetch each file to parse, chunk and store it
in the vector database.

## In scope

- Sign up, sign in, sign out (email and password)
- Sessions: each user has their own, and picks one to work in
- Upload several files at once, list them, delete them
- A small Python helper that fetches uploaded files for the later chunking step

## Out of scope

- Parsing, chunking, embeddings, search and chat
- Deleting a whole session
- Per-user storage limits (add before opening the site to the public)

## Stack

- Website: React + Vite + TypeScript, with `@supabase/supabase-js`
- Python helper: Python 3.11+, with `supabase` and `python-dotenv`
- No separate backend. The browser talks to Supabase, and the database rules
  decide what each user can access.

## Files

```
supabase/setup.sql            bucket, tables and access rules (already written)
web/src/lib/supabase.ts       creates the client
web/src/lib/documents.ts      upload, list, delete
web/src/pages/                sign-in page, documents page
worker/storage.py             fetches uploaded files
worker/test_storage.py
```

## Setup done by the developer

1. Save the provided `supabase_setup.sql` as `supabase/setup.sql`, and run it
   once in the Supabase SQL Editor. Claude Code must not rewrite the rules.
2. Create the env files. Both must be in `.gitignore`.

```
# web/.env.local
VITE_SUPABASE_URL=
VITE_SUPABASE_PUBLISHABLE_KEY=     # sb_publishable_...

# worker/.env
SUPABASE_URL=
SUPABASE_SECRET_KEY=               # sb_secret_...
```

The secret key ignores all access rules. It must never appear in `web/`, in any
variable starting with `VITE_`, or in Git.

## Storage layout

- Private bucket: `documents`
- Path: `{user_id}/{document_id}`, with no file extension
- The original name is kept in `documents.file_name`
- Always build the path from the IDs. Never accept a path from user input.

## Upload rules

- Allowed: `.pdf`, `.docx`, `.txt`, `.md`
- Maximum 20 MB per file. Reject empty files.
- Check both in the browser before uploading, and show the reason. The bucket
  enforces type and size again.

## Upload flow

For each selected file, at most 3 at a time:

1. Create `document_id` with `crypto.randomUUID()`.
2. Upload to `{user_id}/{document_id}`. Set `contentType` from the file
   extension, because browsers often leave it empty for `.md`.
3. Insert into `documents`: `id`, `session_id` and `file_name` only. The
   database fills in `owner_id` and sets `status` to `uploaded`.
4. If step 3 fails, delete the uploaded file.

One failed file must not stop the others.

## Pages

**Sign in:** email and password, with a link to sign up. Signed-out users who
open any other page are sent here.

**Documents:**

- Session picker with a "New session" button. If the user has no session,
  create one called "My session".
- File picker with drag and drop, for multiple files
- A line per file while uploading: waiting, uploading, done or failed + reason
- Table of documents in the selected session: name, status, upload time, delete
- Clear messages for an empty list and for a failed load

**Delete:** ask for confirmation, remove the file from storage first, then
delete the `documents` row. If removing the file fails, keep the row and show
the error.

## Handoff to chunking

The `documents` table is the to-do list for the next step:

| Status       | Meaning                   |
| ------------ | ------------------------- |
| `uploaded`   | Waiting to be processed   |
| `processing` | A worker is working on it |
| `ready`      | Chunks are saved          |
| `failed`     | See the `error` column    |

This feature only creates `uploaded` rows. Users cannot change the status.

`worker/storage.py` provides:

```python
def list_uploaded(limit: int = 10) -> list[dict]:
    """Oldest documents with status 'uploaded'."""

def download_document(doc: dict, folder: Path) -> Path:
    """Save the file as {folder}/{id}{extension} and return the path."""
```

- Build the storage path from `owner_id` and `id`.
- Take the extension from `file_name`, in lower case, and allow only the four
  types above. Use nothing else from `file_name` in the path.
- Running `python storage.py` downloads the waiting files into `downloads/`, so
  they can be passed to `doc_parsing.py`. It does not change their status.

## Tests

**Automatic:**

- [ ] Files with a wrong type, over 20 MB or empty are rejected
- [ ] If adding the row fails, the uploaded file is deleted
- [ ] One failed file does not stop the others
- [ ] `download_document` builds the right path and extension, and ignores
      names such as `../../x.pdf`

**By hand, on the real project with two accounts, A and B:**

- [ ] A uploads 5 files together and sees all 5
- [ ] B sees none of A's sessions, documents or files
- [ ] B cannot download A's file using its exact path
- [ ] After A deletes a document, both the row and the file are gone
- [ ] `python storage.py` downloads A's files, and they open correctly

## Done when

- [ ] All tests above pass
- [ ] Searching the built website (`web/dist`) for `sb_secret_` finds nothing
- [ ] The README explains setup and how to run both parts

## Build order

Stop after each step so it can be checked.

1. Supabase client, sign up, sign in, sign out
2. Sessions
3. Upload and document list
4. Delete
5. Python helper
