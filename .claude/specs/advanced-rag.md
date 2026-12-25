# Spec: Advanced RAG

## Goal

Better search and faster-feeling answers. Keep it simple.

```
Now:  question + previous question -> 5 closest by meaning -> LLM -> answer

New:  question -> rewrite if it is a follow-up
               -> 5 best by meaning and by words
               -> LLM -> answer appears as it is written
```

Runs locally for now. The embedding model stays `BAAI/bge-small-en-v1.5`.
No reranker, and no new packages.

Where this differs from `naive-rag.md` or `api.md`, this spec wins.

## Do not change

- `setup.sql`, `ingestion.sql` and `match_chunks`
- The existing endpoints, sign-in and limits
- `rag/` imports nothing from `api/` or `worker/`

Build the steps in order. After each one, run the tests and stop so I can try it.

## Step 1: Hybrid search

Search by meaning misses exact names, codes and rare words.

- I run the provided `supabase/hybrid_search.sql` in the Supabase SQL Editor.
  Do not rewrite it. It matches any word on purpose.
- In `rag/answer.py`, call `hybrid_search` in place of `match_chunks`, with
  `p_session_id`, `p_query_embedding`, `p_query_text` and `p_match_count=30`.
- Give the first 5 rows to the LLM. Asking for 30 lets both searches look
  further before they are merged.
- The question is embedded with its prefix as now. `p_query_text` has no prefix.

- [ ] A question with an exact code or name finds the passage that contains it
- [ ] Another user's session returns nothing

## Step 2: File name in every chunk

A chunk such as "the batch size is 32" does not say which document it is from.

- Put the file name, without its extension and cut to 100 characters, on its
  own line in front of `embed_text`. Both searches use `embed_text`.
- Use `documents.file_name`, not the name of the downloaded temporary file.
- Leave `text` as it is, so sources look the same.

- [ ] A newly processed document has the name in `embed_text`
- [ ] Tell me to delete and upload my old documents again

## Step 3: Rewrite follow-up questions

Today the previous question is always added to the new one. After a change of
topic, this searches for the wrong thing.

- No earlier messages: search with the question as it is.
- Otherwise, one LLM call gets the earlier questions and the new one, and
  returns the new question written so that it makes sense alone. A question
  that already does is returned unchanged. It returns only the question.
- Use the same model and key as the answer, with a 10-second timeout.
- If the call fails or returns nothing, search as now (previous question + new).
  A failed rewrite never stops an answer.
- Use the rewritten question only for search. The answer prompt and the saved
  message keep the user's own words.
- It still counts as one question toward the user's limit.

- [ ] "Explain sick leave" then "What about interns?" searches for sick leave
      for interns
- [ ] A new topic is searched without the old one

## Step 4: Streaming answers

### API

New endpoint `POST /api/sessions/{session_id}/chat/stream`, with the same body,
checks and limits as `/chat`. Keep `/chat` working. Both share the same
rewrite, search and prompt code.

The response is `application/x-ndjson`, one JSON object per line:

```
{"type": "delta", "text": "Employees get "}
{"type": "done", "message": { ...same object that /chat returns }}
{"type": "error", "code": "AI_BUSY", "message": "..."}
```

- Sign-in, limit and session errors happen before streaming and return the
  usual JSON error.
- LLM errors are sent as an `error` line, with the codes and messages that
  `api/main.py` uses now.
- Citations are cleaned when the answer is complete: `done` holds the result of
  `cite`, and only then is the message saved.
- If the stream fails or is empty, save nothing.
- If no chunks are found, send `done` with the current "nothing found" message.

### Website

- Add a streaming call in `lib/api.ts` that reads the response with `fetch`,
  with the same sign-in and error handling as `request`. A line can arrive in
  pieces, so only parse complete lines.
- In `Chat.tsx`, show "Searching your documents..." until the first text, then
  the text as it grows. On `done`, replace it with the normal answer, which has
  the citation buttons.
- On an error, remove the partial answer, show the message and put the question
  back in the box, as now.
- Keep scrolling to the newest text while it grows. Screen readers should hear
  the finished answer, not every piece.

- [ ] Text appears before the whole answer is ready
- [ ] Sources and citation buttons work after it finishes
- [ ] The answer is still there after reloading the page
- [ ] It works with the free model and with a user's own key

## Done when

- [ ] All boxes above are ticked
- [ ] All existing tests pass, with new tests for the rewrite fallback and for
      a stream that ends in an error
- [ ] README describes the new search and streaming
