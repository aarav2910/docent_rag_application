create table messages (
  id uuid primary key default gen_random_uuid(),
  session_id uuid not null,
  owner_id uuid not null default auth.uid(),
  question text not null,
  answer text not null,
  sources jsonb not null default '[]',
  created_at timestamptz not null default now(),
  foreign key (session_id, owner_id)
    references sessions (id, owner_id) on delete cascade
);

create index messages_session_idx on messages (session_id, created_at);

alter table messages enable row level security;

create policy "own messages" on messages for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));

revoke all on messages from anon, authenticated;
grant select on messages to authenticated;
grant insert (session_id, question, answer, sources) on messages to authenticated;
grant all on messages to service_role;

-- Lets users restart ingestion of their own finished or failed documents.
-- Returns false when the document is not theirs or is already in the queue.
create function requeue_document(p_document_id uuid)
returns boolean
language plpgsql
security definer
set search_path = ''
as $$
begin
  update public.documents
  set status = 'uploaded', attempts = 0, lease_until = null, error = null
  where id = p_document_id
    and owner_id = (select auth.uid())
    and status in ('ready', 'failed');
  return found;
end;
$$;

revoke execute on function requeue_document(uuid) from public, anon;
grant execute on function requeue_document(uuid) to authenticated;