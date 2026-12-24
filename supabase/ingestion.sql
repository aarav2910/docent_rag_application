alter table documents
  add column chunk_count int,
  add column embedding_model text;

alter table chunks
  add column search tsvector
    generated always as (to_tsvector('english', embed_text)) stored;

create index documents_queue_idx on documents (status, created_at);
create index chunks_owner_idx on chunks (owner_id);
create index chunks_search_idx on chunks using gin (search);
create index chunks_embedding_idx on chunks
  using hnsw (embedding vector_cosine_ops);