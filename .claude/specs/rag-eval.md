# Spec: RAG evaluation on the Open RAG Benchmark

## Goal

Run the app's own RAG on 100 answer papers and 150 distractor papers, then store
latency, cost, correctness and a retriever check for each question, with averages.

```
PDFs -> pypdf text -> app's chunking -> OpenAI embeddings -> local Postgres
question -> app's hybrid search -> app's prompt -> OpenAI chat model -> DeepEval
```

## Rules

- Everything new goes in `backend/eval/`, with its own `.venv`.
- Use the app's code for chunking, embedding, search, prompt, LLM call and
  citations. Do not copy it. A change in `rag/` must change the scores.
- Only text extraction differs: pypdf in place of Docling. No images, no OCR.
- Never touch Supabase. Set `DATABASE_URL` to the local server before calling
  `worker.db`, and stop if `db.database_url()` returns anything else.
- The app must behave as before.

## Files

```
backend/eval/
  config.py          models, prices, paths, SEED = 42
  dataset.py         choose papers and questions, download PDFs
  load.py            PDF text -> chunks -> local database
  run.py             answer, judge, save results
  requirements.txt
  .env.example       OPENAI_API_KEY only (allow it in .gitignore)
  data/              PDFs and local database (add to .gitignore)
  results/
```

Requirements: `deepeval`, `pypdf`, `pgserver`, `tiktoken`, `numpy`, and what the
imported app code needs (`openai`, `docling-core[chunking]`, `transformers`,
`psycopg[binary]`, `pgvector`, `supabase`, `python-dotenv`, `pydantic`). Not `docling`.

Settings in `config.py`:

| Setting              | Value                                     |
| -------------------- | ----------------------------------------- |
| Embedding            | the app's (`text-embedding-3-small`, 384) |
| Chat model           | `gpt-6-luna`                              |
| Judge model          | `gpt-6-luna`, a separate setting          |
| Prices per 1M tokens | chat $0.10 in, $0.50 out; embedding $0.02 |

## Step 1: Dataset

Source: `vectara/open_ragbench` on Hugging Face, folder `official/pdf/arxiv/`.
Download only `queries.json`, `answers.json`, `qrels.json` and `pdf_urls.json`.
The `corpus/` folder is not needed.

- Answer papers are the `doc_id`s in `qrels.json`. Distractors are the other
  papers in `pdf_urls.json`. Expect 400 and 600; stop if the counts differ.
- With the fixed seed, choose 100 and 150. Take every question about those 100.
- Download the PDFs from arXiv one at a time, 3 seconds apart. Skip files
  already there. If one fails twice, use the next paper in the shuffled order.
- Save the chosen papers and questions in `data/manifest.json`, so every run uses
  the same ones.

- [ ] Show me the number of papers and questions, by `source` type

## Step 2: Load

- Start a local Postgres with `pgserver` in `data/db`, kept between runs. Create
  the tables once with `SUPABASE_STUB` from `worker/tests/local_db.py`, then
  `setup.sql`, `ingestion.sql` and `hybrid_search.sql`.
- Create one user and one session that holds all 250 papers.
- Read each PDF with pypdf's `PdfReader`. Build a `DoclingDocument` with one text
  item per page that has text, including its page number, and pass it to
  `chunk_document`.
- Use the paper id as the file name, and add it to the chunks with the app's
  `add_file_name`. Move that function and `NAME_CHARS` from `worker/ingest.py` to
  `rag/chunking.py`, so eval does not need Docling. Nothing else in the app changes.
- Before embedding, count the tokens, show the cost and ask me to continue.
- Embed with `rag.embedding.embed`, and store with `worker.db.save`.
  `save` only accepts a document row that is `processing`, so insert it that way.
- Skip papers already loaded. Report papers with no text.
- `--reload` empties the local database and loads again, for when chunking or
  embedding changes.

- [ ] 250 papers are ready, and one question returns sensible chunks

## Step 3: Answer

- Call `rag.answer.prepare` unchanged. Pass it a small local client with
  `rpc("hybrid_search", ...)` running on local Postgres and `table("messages")`
  returning no history, so every question stands alone.
- Chat settings: `OwnModel("openai", CHAT_MODEL, key)`. The app's default settings
  send `temperature` and `max_tokens`, which newer OpenAI models may refuse.
- Call `rag.llm.request_completion` with the messages, because its response has the
  token counts. Then use `cite` and `remove_citations`.
- One question at a time, so latency is fair. Retry a rate limit after a wait, but
  time only the attempt that worked.

## Step 4: Judge with DeepEval

| Check                        | How                                                              | Score  |
| ---------------------------- | ---------------------------------------------------------------- | ------ |
| Correctness                  | `GEval` comparing answer and expected answer                     | 0-1    |
| Retriever: context recall    | `ContextualRecallMetric` on the 5 chunks, `include_reason=False` | 0-1    |
| Retriever: right paper found | no LLM: is the `qrels` paper among the 5 chunks?                 | 0 or 1 |

- Give `GEval` fixed `evaluation_steps`, not `criteria`: the facts must agree with
  the expected answer, missing key facts lower the score, different wording is
  fine, and "I couldn't find this" scores 0.
- Use `SingleTurnParams` and `OpenAIModel`, the current DeepEval names.
- Set `DEEPEVAL_TELEMETRY_OPT_OUT=YES`. No Confident AI login.
- Judging is not part of the latency.

## Step 5: Results

Each run writes `results/<date-time>_<name>/`:

- `results.csv`, one row per question: id, source type, question, expected answer,
  answer, expected paper, papers found, correctness and its reason, context recall,
  right paper found, search seconds, LLM seconds, total seconds, tokens in, tokens
  out, RAG cost, judge cost, error
- `summary.json`: averages of every score, latency (average, median, 95th
  percentile), cost per question and in total, number of failures, the same scores
  for each source type, and the settings, seed and Git commit

Also add one line per run to `results/summary.csv`, to compare runs.

- RAG cost is question embedding plus answer. Keep it separate from judge cost,
  which DeepEval gives as `evaluation_cost`.
- Save each row as soon as it is done. A stopped run continues with `--resume`.
- A failed answer counts as 0 for correctness and is listed. A failed judge call is
  left empty, left out of the average, and counted.

## Commands (from `backend/`)

```sh
eval/.venv/bin/python -m eval.dataset
eval/.venv/bin/python -m eval.load
eval/.venv/bin/python -m eval.run --name baseline          # 50 questions
eval/.venv/bin/python -m eval.run --name baseline --all    # every question
```

The 50 questions are chosen with the seed and are the same in every run. Show the
expected cost before `--all` and ask me to continue.

## Done when

- [ ] The 50-question run finishes and prints the averages
- [ ] I have read 10 judged answers and agree with the scores
- [ ] `--all` works, and `--resume` continues a stopped run without repeating rows
- [ ] All existing tests pass, with small tests for the averages, the cost and the
      right-paper check (no real API calls)
- [ ] README explains how to run it and credits the dataset (CC-BY-NC-4.0)

Stop after each step so I can check it.
