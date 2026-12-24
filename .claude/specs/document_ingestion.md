# Spec: Document ingestion

## Goal

A Python worker takes each uploaded document from Supabase, extracts the text,
splits it into chunks, creates embeddings, saves them in the online vector
database and updates the document status.

```
uploaded -> processing -> ready
                      \-> failed
```

The vector database is the same Supabase project: Postgres with pgvector.

## Depends on

- `document-upload.md`: `documents` table, `chunks` table, `worker/storage.py`
- `doc_parsing.md`: turns a file into a `DoclingDocument`. If the code does not
  exist yet, build it from that spec first. If it only works as a script, add a
  function `parse_document(path) -> DoclingDocument` and keep the script working.

## Out of scope

- Search page, chat and LLM answers
- Upload changes, except showing status on the documents page
- Several workers at once (the design allows it, but do not build it now)

## Files

```
supabase/ingestion.sql     new columns and indexes (already written)
worker/db.py               claim, save, mark failed
worker/chunking.py         DoclingDocument -> list of chunks
worker/embedding.py        texts -> vectors
worker/ingest.py           runs the whole flow
worker/check_search.py     quick search from the command line
worker/tests/
```

## Setup done by the developer

1. Save the provided `ingestion.sql` as `supabase/ingestion.sql`, and run it
   once in the Supabase SQL Editor.
2. In Supabase, press **Connect**, copy the **Session pooler** string (port
   5432), and add it to `worker/.env`:

```
DATABASE_URL=          # contains the database password; ignores access rules
```

Like the secret key, this must stay out of `web/`, logs and Git.

Packages: `docling[rapidocr]==2.159.1`, `sentence-transformers`,
`psycopg[binary]`, `pgvector`, `supabase`, `python-dotenv`.

## Flow for one document

### 1. Claim

Run this and commit straight away:

```sql
update documents
set status = 'processing', attempts = attempts + 1,
    lease_until = now() + interval '60 minutes', error = null
where id = (
  select id from documents
  where attempts < 3
    and (status = 'uploaded'
         or (status = 'processing' and lease_until < now()))
  order by created_at
  for update skip locked limit 1
)
returning id, owner_id, file_name, attempts;
```

If a worker crashes, its document becomes available again after 60 minutes.
Do not keep a database connection open during steps 2 to 4.

### 2. Download

Use `download_document` with a temporary folder. Delete the folder afterwards,
also when something fails.

### 3. Extract text

Call `parse_document(path)`. OCR stays off for digital pages and on for scanned
pages, as in `doc_parsing.md`.

### 4. Chunk

Use Docling's `HybridChunker`:

- Tokenizer: the one from the embedding model, `max_tokens=400`
- `merge_peers=True`, `repeat_table_header=True`
- **Tables must be written as Markdown.** With Docling's default table format,
  large tables are cut in the middle of a row.

```python
class MarkdownTables(ChunkingSerializerProvider):
    def get_serializer(self, doc):
        return ChunkingDocSerializer(
            doc=doc, table_serializer=MarkdownTableSerializer()
        )

chunker = HybridChunker(
    tokenizer=tokenizer,
    merge_peers=True,
    repeat_table_header=True,
    serializer_provider=MarkdownTables(),
)
```

For each chunk:

| Column                   | Value                                                   |
| ------------------------ | ------------------------------------------------------- |
| `chunk_index`            | 0, 1, 2, ... in document order                          |
| `text`                   | `chunk.text`                                            |
| `embed_text`             | `chunker.contextualize(chunk)`, which adds the headings |
| `heading_path`           | `chunk.meta.headings`, or empty                         |
| `page_start`, `page_end` | Lowest and highest page; empty for DOCX, TXT, MD        |

- Remove `\x00` from all text and headings, because Postgres rejects it.
- Skip chunks that contain only spaces.
- If no chunks remain, fail with "No text found in this file".

### 5. Embed

- Model: `BAAI/bge-small-en-v1.5` (384 numbers per chunk, free, runs locally)
- Embed `embed_text`, not `text`
- Batches of 32, `normalize_embeddings=True`
- Load the model once, when the worker starts

### 6. Save

Do all of this in **one transaction**:

```sql
update documents
set status = 'ready', chunk_count = %(count)s, embedding_model = %(model)s,
    lease_until = null, error = null
where id = %(id)s and status = 'processing' and attempts = %(attempts)s;
```

1. Run the update above. If it changes 0 rows, roll back and stop: the user
   deleted the document, or another worker has taken it.
2. Delete any existing chunks of this document.
3. Insert the new chunks, using the document's `owner_id`.

This way users never see half a document, and a retry never creates duplicates.

## When something fails

| Problem                                                | Action                                             |
| ------------------------------------------------------ | -------------------------------------------------- |
| Corrupt, password-protected, unsupported or empty file | `failed` at once                                   |
| Network, database, timeout or unknown error            | Back to `uploaded`; `failed` after the 3rd attempt |
| Document was deleted during processing                 | Stop quietly                                       |

- Update the status only where `id`, `status = 'processing'` and `attempts`
  still match, as in step 6.
- `error` is shown to the user. Write one short, clear sentence. The full error
  goes to the worker's log.
- Never log document text or keys.
- One failed document must not stop the worker.

Before each claim, close documents that crashed three times:

```sql
update documents
set status = 'failed', lease_until = null,
    error = 'Processing stopped unexpectedly. Please upload the file again.'
where status = 'processing' and attempts >= 3 and lease_until < now();
```

## Commands

```
python ingest.py           keep running; check for new documents every 5 seconds
python ingest.py --once    process everything waiting, then stop
python check_search.py --document <id> "How many sick days do I get?"
```

- `ingest.py` prints one line per document: name, chunks, seconds, result.
- Ctrl+C finishes the current document, then stops.
- `check_search.py` prints the 5 closest chunks with score, heading and pages.
  It orders by `embedding <=> question_vector`. Put this in front of the
  question only, never in front of chunks:
  `Represent this sentence for searching relevant passages: `

## Website change

On the documents page:

- Show the status, the number of chunks when `ready`, and `error` when `failed`
- Refresh every 5 seconds while any document is `uploaded` or `processing`

## Tests

**Automatic:**

- [ ] A 40-row table is split between rows, and every chunk has the header row
- [ ] No `embed_text` is over 400 tokens
- [ ] Chunks keep their headings and correct page numbers
- [ ] A TXT file without headings works
- [ ] An empty file ends as `failed` with a clear message
- [ ] A temporary error goes back to `uploaded`, and to `failed` the 3rd time
- [ ] If saving fails halfway, no chunks remain
- [ ] The temporary folder is deleted after success and after failure

**By hand, on the real project:**

- [ ] Upload a digital PDF, a scanned PDF, a DOCX, a TXT and an MD: all `ready`
- [ ] Stop the worker with `kill -9` during a file, set its `lease_until` to the
      past, restart: it ends `ready` with no duplicate chunks
- [ ] Delete a document during processing: no chunks remain
- [ ] `check_search.py` finds the right passage for 5 questions
- [ ] Signed in as user B, the `chunks` table shows nothing from user A

## Build order

Stop after each step so it can be checked.

1. `chunking.py`, tested on local files
2. `embedding.py`
3. `db.py`: claim, save, failures
4. `ingest.py` with `--once`, then the continuous mode
5. `check_search.py`
6. Status on the documents page
