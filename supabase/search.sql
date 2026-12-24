create or replace function match_chunks(
  p_session_id uuid,
  p_query_embedding vector(384),
  p_match_count int default 5
)
returns table (
  chunk_id bigint, document_id uuid, file_name text, text text,
  heading_path text[], page_start int, page_end int, score float
)
language sql stable
security invoker
set search_path = public, extensions
as $$
  with mine as materialized (
    select c.id, c.document_id, d.file_name, c.text, c.heading_path,
           c.page_start, c.page_end, c.embedding
    from chunks c
    join documents d on d.id = c.document_id
    where d.session_id = p_session_id
      and d.status = 'ready'
  )
  select id, document_id, file_name, text, heading_path,
         page_start, page_end, 1 - (embedding <=> p_query_embedding)
  from mine
  order by embedding <=> p_query_embedding
  limit least(greatest(p_match_count, 1), 20);
$$;

revoke execute on function match_chunks(uuid, vector, int) from public, anon;
grant execute on function match_chunks(uuid, vector, int) to authenticated;