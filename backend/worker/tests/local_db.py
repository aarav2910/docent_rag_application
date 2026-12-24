"""A throwaway local Postgres for tests, never the Supabase project."""

import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch

import pgserver
import psycopg

from worker import db

SQL = Path(__file__).resolve().parents[3] / "supabase"

# The parts of Supabase that setup.sql expects to exist already
SUPABASE_STUB = """
create role anon;
create role authenticated;
create role service_role;
create schema auth;
create table auth.users (id uuid primary key);
create function auth.uid() returns uuid language sql as 'select null::uuid';
create schema storage;
create table storage.buckets (id text primary key, name text, public boolean,
  file_size_limit bigint, allowed_mime_types text[]);
create table storage.objects (bucket_id text, name text);
create function storage.foldername(name text) returns text[]
  language sql as 'select string_to_array(name, ''/'')';
"""


def setUpModule():
    global server, folder
    folder = tempfile.TemporaryDirectory()
    server = pgserver.get_server(folder.name, cleanup_mode="stop")
    with psycopg.connect(server.get_uri()) as conn:
        conn.execute(SUPABASE_STUB)
        conn.execute((SQL / "setup.sql").read_text())
        conn.execute((SQL / "ingestion.sql").read_text())


def server_uri() -> str:
    return server.get_uri()


def tearDownModule():
    server.cleanup()
    folder.cleanup()


class LocalDatabaseTest(unittest.TestCase):
    """Each test starts with one user and no documents."""

    def setUp(self):
        patcher = patch.object(db, "database_url", return_value=server_uri())
        patcher.start()
        self.addCleanup(patcher.stop)
        self.owner = uuid.uuid4()
        self.session = uuid.uuid4()
        self.run_sql("delete from auth.users")
        self.run_sql("insert into auth.users values (%s)", self.owner)
        self.run_sql(
            "insert into sessions (id, owner_id) values (%s, %s)", self.session, self.owner
        )

    def run_sql(self, query, *values):
        with psycopg.connect(server_uri()) as conn:
            cursor = conn.execute(query, values)
            return cursor.fetchall() if cursor.description else None

    def add(self, file_name="a.pdf", status="uploaded", attempts=0, lease="null", age=0):
        document_id = uuid.uuid4()
        self.run_sql(
            "insert into documents (id, owner_id, session_id, file_name, status, attempts,"
            f" lease_until, created_at) values (%s, %s, %s, %s, %s, %s, {lease},"
            " now() - make_interval(mins => %s))",
            document_id, self.owner, self.session, file_name, status, attempts, age,
        )
        return document_id

    def row(self, document_id):
        return self.run_sql(
            "select status, attempts, error, lease_until, chunk_count, embedding_model"
            " from documents where id = %s",
            document_id,
        )[0]

    def chunk_count(self):
        return self.run_sql("select count(*) from chunks")[0][0]
