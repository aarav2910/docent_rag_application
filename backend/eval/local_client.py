"""As much of the Supabase client as `rag.answer.prepare` uses, on local Postgres."""

from types import SimpleNamespace

import psycopg
from psycopg.rows import dict_row

SEARCH = (
    "select * from hybrid_search(%(p_session_id)s, %(p_query_embedding)s::vector,"
    " %(p_query_text)s, %(p_match_count)s)"
)


class NoHistory:
    """The messages table, always empty, so every question stands alone."""

    def select(self, *args, **options):
        return self

    eq = order = limit = select

    def execute(self):
        return SimpleNamespace(data=[])


class LocalClient:
    """One connection for a whole run, so that connecting is not timed."""

    def __init__(self, uri: str):
        self.connection = psycopg.connect(uri, autocommit=True, row_factory=dict_row)

    def table(self, name: str) -> NoHistory:
        assert name == "messages"
        return NoHistory()

    def rpc(self, name: str, params: dict) -> SimpleNamespace:
        assert name == "hybrid_search"
        vector = "[" + ",".join(map(str, params["p_query_embedding"])) + "]"

        def execute():
            rows = self.connection.execute(SEARCH, {**params, "p_query_embedding": vector})
            return SimpleNamespace(data=rows.fetchall())

        return SimpleNamespace(execute=execute)

    def close(self) -> None:
        self.connection.close()
