-- Lets users delete their own account. Run after setup.sql. Safe to run again.
--
-- Deleting the user removes their sessions, and with them documents, chunks and
-- messages, and also their usage counts. Stored files are not removed by that,
-- so they have to go first: the API does it, and this function checks.
create or replace function delete_my_account()
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  me uuid := auth.uid();
begin
  if me is null then
    raise exception 'NOT_SIGNED_IN';
  end if;
  if exists (
    select 1 from storage.objects
    where bucket_id = 'documents' and (storage.foldername(name))[1] = me::text
  ) then
    raise exception 'FILES_REMAIN';
  end if;
  delete from auth.users where id = me;
end;
$$;
revoke execute on function delete_my_account() from public, anon;
grant execute on function delete_my_account() to authenticated;
