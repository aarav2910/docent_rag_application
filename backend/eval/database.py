"""The local Postgres of the evaluation. Never Supabase."""

import hashlib
import os
import tempfile
from pathlib import Path

import pgserver
import pgserver.postgres_server
import psycopg
from dotenv import dotenv_values
from pydantic import SecretStr

from eval import config
from worker import db

SQL = Path(__file__).resolve().parents[2] / "supabase"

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

SCHEMA = ("setup.sql", "ingestion.sql", "hybrid_search.sql")


def openai_api_key() -> SecretStr:
    key = dotenv_values(config.HERE / ".env").get("OPENAI_API_KEY")
    if not key:
        raise RuntimeError("Set OPENAI_API_KEY in eval/.env")
    return SecretStr(key)


def socket_dir(pgdata: Path, runtime_path: Path) -> Path:
    """pgserver hands the socket folder to Postgres unquoted, so a space in the
    project's path stops the server. The data stays; only the socket moves."""
    if " " not in str(pgdata):
        return find_socket_dir(pgdata, runtime_path)
    # One for each database, or two of them would fight over one socket
    name = "rag-eval-" + hashlib.sha256(str(pgdata).encode()).hexdigest()[:10]
    folder = Path(tempfile.gettempdir()) / name
    folder.mkdir(exist_ok=True)
    return folder


find_socket_dir = pgserver.postgres_server.find_suitable_socket_dir
pgserver.postgres_server.find_suitable_socket_dir = socket_dir


def start() -> str:
    """Start the server, create the tables once, and point worker.db at it.
    The search function is replaced every time."""
    config.DATABASE.mkdir(parents=True, exist_ok=True)
    server = pgserver.get_server(config.DATABASE, cleanup_mode="stop")
    uri = server.get_uri()
    # Set first: worker/.env holds the real database, and does not override this
    os.environ["DATABASE_URL"] = uri
    if db.database_url() != uri:
        raise RuntimeError("Stopped: worker.db does not point at the local database.")
    with psycopg.connect(uri) as conn:
        if conn.execute("select to_regclass('public.chunks')").fetchone()[0] is None:
            conn.execute(SUPABASE_STUB)
            for name in SCHEMA:
                conn.execute((SQL / name).read_text())
        else:
            # "create or replace", so a change to the search takes effect
            conn.execute((SQL / "hybrid_search.sql").read_text())
    return uri


def create_session() -> None:
    with db.connect() as conn:
        conn.execute(
            "insert into auth.users values (%s) on conflict do nothing", (config.USER_ID,)
        )
        conn.execute(
            "insert into sessions (id, owner_id) values (%s, %s) on conflict do nothing",
            (config.SESSION_ID, config.USER_ID),
        )


def empty() -> None:
    """Delete every paper. The tables stay."""
    with db.connect() as conn:
        conn.execute("delete from auth.users")  # everything else goes with it
