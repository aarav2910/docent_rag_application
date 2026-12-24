create extension if not exists vector;

insert into storage.buckets (id, name, public, file_size_limit, allowed_mime_types)
values ('documents', 'documents', false, 20971520, array[
  'application/pdf',
  'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
  'text/plain', 'text/markdown']);

create table sessions (
  id uuid primary key default gen_random_uuid(),
  owner_id uuid not null default auth.uid() references auth.users on delete cascade,
  title text not null default 'New session',
  created_at timestamptz not null default now(),
  unique (id, owner_id)
);

create table documents (
  id uuid primary key,
  owner_id uuid not null default auth.uid(),
  session_id uuid not null,
  file_name text not null,
  status text not null default 'uploaded',
  attempts int not null default 0,
  lease_until timestamptz,
  error text,
  created_at timestamptz not null default now(),
  unique (id, owner_id),
  foreign key (session_id, owner_id)
    references sessions (id, owner_id) on delete cascade
);

create table chunks (
  id bigint generated always as identity primary key,
  document_id uuid not null,
  owner_id uuid not null,
  chunk_index int not null,
  text text not null,
  embed_text text not null,
  heading_path text[],
  page_start int,
  page_end int,
  embedding vector(384) not null,
  unique (document_id, chunk_index),
  foreign key (document_id, owner_id)
    references documents (id, owner_id) on delete cascade
);

alter table sessions  enable row level security;
alter table documents enable row level security;
alter table chunks    enable row level security;

create policy "own sessions" on sessions for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));
create policy "own documents" on documents for all to authenticated
  using (owner_id = (select auth.uid()))
  with check (owner_id = (select auth.uid()));
create policy "read own chunks" on chunks for select to authenticated
  using (owner_id = (select auth.uid()));

revoke all on sessions, documents, chunks from anon, authenticated;
grant select, delete on sessions, documents to authenticated;
grant insert (title), update (title) on sessions to authenticated;
grant insert (id, session_id, file_name) on documents to authenticated;
grant select on chunks to authenticated;
grant all on sessions, documents, chunks to service_role;

create policy "upload to own folder" on storage.objects
  for insert to authenticated with check (
    bucket_id = 'documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "read own files" on storage.objects
  for select to authenticated using (
    bucket_id = 'documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text);
create policy "delete own files" on storage.objects
  for delete to authenticated using (
    bucket_id = 'documents'
    and (storage.foldername(name))[1] = (select auth.uid())::text);