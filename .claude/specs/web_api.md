# Spec: Website on the API

## Goal

The website uses the API for everything after sign-in, and gets a chat page.

```
sign-up, sign-in   website -> Supabase
everything else    website -> API -> Supabase
```

## Depends on

- `api.md` and `naive-rag.md`: built and running
- `document-upload.md`: the current website
- The worker, for documents to become `ready`

## Out of scope

Changes to the API, the worker or the database. Streaming answers, sharing,
admin pages, deployment.

## Main rules

1. Supabase is used in the browser only for sign-up, sign-in, sign-out and
   reading the current token. No other `supabase.from` or `supabase.storage`
   calls remain.
2. The website holds no LLM key, secret key or database URL.
3. Answers, file names and source text are shown as plain text, never as HTML.

## Setup

Add to `web/.env.local`:

```
VITE_API_URL=http://localhost:8000
```

The API's `ALLOWED_ORIGIN` is already `http://localhost:5173`.

## Files

```
web/src/lib/api.ts            fetch with the token, errors, the base URL
web/src/lib/sessions.ts       now calls the API
web/src/lib/documents.ts      now calls the API
web/src/lib/chat.ts           ask, history, citations
web/src/pages/SessionPicker.tsx   adds rename and delete
web/src/pages/Uploader.tsx        as now
web/src/pages/DocumentTable.tsx   adds download and process again
web/src/pages/Chat.tsx            new
```

## Calling the API

- Read the token with `supabase.auth.getSession()` before **every** request. Do
  not keep a copy, because it expires and is renewed.
- On 401, sign the user out of this browser and show the sign-in page.
- Errors arrive as `{"error": {"code", "message"}}`. Show `message`; use `code`
  to decide what to do. If the API cannot be reached, say "Cannot reach the
  server."
- Never log tokens, questions or answers.

## Page

One page: the session picker, then two tabs, **Documents** and **Chat**, for the
selected session.

### Sessions

- List with `limit=100`, newest first. Create "My session" if there is none.
- **New session**, **Rename** (1 to 100 characters) and **Delete**.
- Delete asks for confirmation and says that the session's files and chat
  history are removed for good. Afterwards select the newest remaining session,
  or create "My session".

### Documents

- Upload as now: one request per file, 3 at a time, each with its own state. The
  browser keeps its type and size checks. Show the API's message for a refused
  file, including the document and upload limits.
- Table: name, status, chunk count or error, upload time.
- Refresh every 5 seconds while a document is `uploaded` or `processing`, as now.
- **Download:** ask for the link when clicked, and open it at once. It lasts 60
  seconds, so never store it.
- **Process again:** for `ready` and `failed` only. On `ALREADY_PROCESSING`,
  refresh the list.
- **Delete:** as now.

### Chat

- History: load the latest 50 and show the oldest at the top. **Load older**
  fetches the previous ones. Skip any message already shown.
- A box for one question, 1 to 1,000 characters. Enter sends, Shift+Enter adds a
  line. While waiting, show "Thinking…" and block a second question.
- On an error, show the message and keep the question in the box.
- Each `[n]` in an answer is a button that shows its source: file name, heading,
  pages and text.
- If the returned `id` is `null`, say the answer was not saved.
- Show "n of 30 questions used today", from `GET /api/me`, updated after each
  question.
- With no `ready` document in the session, say so above the box.
- Changing session clears the chat. A late answer must never appear in another
  session.

## Known limit

The database rules still let a signed-in user call Supabase directly, which
skips the API's limits and file content checks. They can only ever reach their
own data. Closing this needs changes to the database rules and the API, so it
must be decided before the site is made public.

## Tests

**Automatic (fake `fetch` and Supabase):**

- [ ] Every request carries the current token
- [ ] 401 signs the user out
- [ ] An API error shows its message; no connection shows "Cannot reach the
      server."
- [ ] At most 3 uploads run at once, and one failure does not stop the others
- [ ] History is shown oldest first, without repeats
- [ ] An answer splits into text and citation buttons; a number with no source
      stays as text

**By hand, with the API, worker and website running, users A and B:**

- [ ] Create, rename and delete a session
- [ ] Upload, wait for `ready`, download, process again, delete
- [ ] Ask a question, then a follow-up; open a source
- [ ] Reload: the history is still there
- [ ] The 6th question in a minute shows the limit message
- [ ] B sees none of A's sessions, documents or messages
- [ ] In the browser's network tab, only sign-in calls go to Supabase (download
      links are the exception)

## Done when

- [ ] All tests above pass and `npm run build` succeeds
- [ ] `web/dist` holds no secret key and no LLM key
- [ ] The README explains how to run the website, API and worker together

## Build order

Stop after each step so it can be checked.

1. `api.ts`, and sessions (list, create, rename, delete)
2. Documents: upload, list, delete
3. Download and process again
4. Chat: ask and history
5. Sources and the question count
