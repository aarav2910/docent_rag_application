-- Finds the best chunks of one session by meaning and by words, and merges both
-- lists with reciprocal rank fusion. Safe to run again.
create or replace function hybrid_search(
  p_session_id uuid,
  p_query_embedding vector(384),
  p_query_text text,
  p_match_count int default 30
)
returns table (
  chunk_id bigint, document_id uuid, chunk_index int, file_name text,
  text text, heading_path text[], page_start int, page_end int, score float
)
language sql stable
security invoker
set search_path = public, extensions
as $$
  with docs as materialized (
    select d.id, d.file_name from documents d
    where d.session_id = p_session_id and d.status = 'ready'
  ),
  -- Any word may match. With the default (all words), a full question
  -- almost never matches a chunk.
  query as materialized (
    select replace(plainto_tsquery('english', p_query_text)::text, '&', '|')::tsquery as words
  ),
  by_meaning as (
    select id, row_number() over (order by distance, id) as place
    from (
      select c.id, (c.embedding <=> p_query_embedding) + 0 as distance
      from chunks c join docs on docs.id = c.document_id
      -- "+ 0" keeps this an exact search. The index would look at all users'
      -- chunks first and could return too few of this session's.
      order by distance, c.id
      limit least(greatest(p_match_count, 1), 100)
    ) closest
  ),
  by_words as (
    select id, row_number() over (order by rank desc, id) as place
    from (
      select c.id, ts_rank(c.search, query.words, 1) as rank
      from chunks c join docs on docs.id = c.document_id cross join query
      where c.search @@ query.words
      order by rank desc, c.id
      limit least(greatest(p_match_count, 1), 100)
    ) closest
  ),
  merged as (
    select id, sum(1.0 / (60 + place))::float as score
    from (select * from by_meaning union all select * from by_words) both_lists
    group by id
    order by score desc, id
    limit least(greatest(p_match_count, 1), 100)
  )
  select c.id, c.document_id, c.chunk_index, docs.file_name, c.text,
         c.heading_path, c.page_start, c.page_end, merged.score
  from merged
  join chunks c on c.id = merged.id
  join docs on docs.id = c.document_id
  order by merged.score desc, c.id;
$$;

revoke execute on function hybrid_search(uuid, vector, text, int) from public, anon;
grant execute on function hybrid_search(uuid, vector, text, int) to authenticated;