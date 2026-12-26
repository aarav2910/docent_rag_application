-- Limits that hold even when someone skips the API and writes to Supabase with
-- their own sign-in. Run after setup.sql and api.sql. Safe to run again.

-- What each user did in the last 24 hours. Only the functions below can touch it,
-- so it survives API restarts and deleting documents, and users cannot clear it.
create table if not exists usage_events (
  id bigint generated always as identity primary key,
  owner_id uuid not null references auth.users on delete cascade,
  kind text not null,
  created_at timestamptz not null default now()
);
create index if not exists usage_events_idx on usage_events (owner_id, kind, created_at);
alter table usage_events enable row level security;
revoke all on usage_events from anon, authenticated;
grant all on usage_events to service_role;

-- 30 documents each, and a daily cap on what costs money: processing.
create or replace function limit_documents()
returns trigger
language plpgsql
security definer
set search_path = ''
as $$
declare
  event_kind text;
  allowed int;
begin
  -- One at a time for each user, so requests sent together cannot all get in
  perform pg_advisory_xact_lock(hashtextextended(new.owner_id::text, 0));
  if tg_op = 'INSERT' then
    -- The same number as max_documents in the API
    if (select count(*) from public.documents where owner_id = new.owner_id) >= 30 then
      raise exception 'DOCUMENT_LIMIT';
    end if;
    event_kind := 'upload';
    allowed := 60;  -- deleting and uploading again does not get round this
  else
    event_kind := 'reprocess';
    allowed := 10;
  end if;
  if (select count(*) from public.usage_events
      where owner_id = new.owner_id and kind = event_kind
        and created_at > now() - interval '24 hours') >= allowed then
    raise exception '%', upper(event_kind) || '_LIMIT';
  end if;
  insert into public.usage_events (owner_id, kind) values (new.owner_id, event_kind);
  return new;
end;
$$;

drop trigger if exists documents_limit on documents;
create trigger documents_limit before insert on documents
  for each row execute function limit_documents();

-- Only "process again" moves a finished document back to the queue. The worker's
-- own retries go from 'processing' and are not counted.
drop trigger if exists documents_reprocess_limit on documents;
create trigger documents_reprocess_limit before update of status on documents
  for each row
  when (old.status in ('ready', 'failed') and new.status = 'uploaded')
  execute function limit_documents();

-- The same 30 for files, which can be uploaded without a document row
create or replace function own_file_count()
returns bigint
language sql stable
security definer
set search_path = ''
as $$
  select count(*) from storage.objects
  where bucket_id = 'documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text;
$$;
revoke execute on function own_file_count() from public, anon;
grant execute on function own_file_count() to authenticated;

drop policy if exists "file limit" on storage.objects;
create policy "file limit" on storage.objects as restrictive
  for insert to authenticated
  with check (bucket_id <> 'documents' or public.own_file_count() < 30);

-- Counts one question for the signed-in user. Returns null if it may be asked,
-- otherwise 'minute' or 'day' for the limit that was reached. The limits come
-- from the API. Calling this directly only uses up the caller's own questions,
-- and the caps here stop such calls from filling the table.
create or replace function count_question(p_own boolean, p_per_minute int, p_per_day int)
returns text
language plpgsql
security definer
set search_path = ''
as $$
declare
  me uuid := auth.uid();
  event_kind text := case when p_own then 'own_question' else 'question' end;
begin
  if me is null then
    raise exception 'NOT_SIGNED_IN';
  end if;
  perform pg_advisory_xact_lock(hashtextextended(me::text, 0));
  delete from public.usage_events
  where owner_id = me and created_at <= now() - interval '24 hours';
  -- A user's own key costs the app no answer, so only its pace is limited
  if (select count(*) from public.usage_events
      where owner_id = me and kind = event_kind)
     >= (case when p_own then 2000 else least(p_per_day, 500) end) then
    return 'day';
  end if;
  if (select count(*) from public.usage_events
      where owner_id = me and kind = event_kind
        and created_at > now() - interval '1 minute') >= least(p_per_minute, 60) then
    return 'minute';
  end if;
  insert into public.usage_events (owner_id, kind) values (me, event_kind);
  return null;
end;
$$;
revoke execute on function count_question(boolean, int, int) from public, anon;
grant execute on function count_question(boolean, int, int) to authenticated;

create or replace function questions_today()
returns bigint
language sql stable
security definer
set search_path = ''
as $$
  select count(*) from public.usage_events
  where owner_id = (select auth.uid()) and kind = 'question'
    and created_at > now() - interval '24 hours';
$$;
revoke execute on function questions_today() from public, anon;
grant execute on function questions_today() to authenticated;
