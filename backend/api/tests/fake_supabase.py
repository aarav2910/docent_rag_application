"""A small in-memory Supabase: rows, files and "users see only their own"."""

import uuid
from types import SimpleNamespace

from postgrest.exceptions import APIError


class FakeSupabase:
    """The shared project. client_for() gives one user's view of it."""

    def __init__(self):
        self.tables = {"sessions": [], "documents": [], "messages": []}
        self.matches = {}  # session id -> what hybrid_search returns
        self.searches = []
        self.files = set()
        self.calls = []  # ("remove", paths) and ("delete", table), in order
        self.storage_error = None
        self.insert_error = None
        self.uploads = {}  # path -> (data, options)
        self.created = 0

    def add(self, table, owner_id, **values):
        self.created += 1
        row = {
            "id": str(uuid.uuid4()),
            "owner_id": owner_id,
            "created_at": f"2026-01-01T00:{self.created // 60:02}:{self.created % 60:02}+00:00",
            **values,
        }
        self.tables[table].append(row)
        return row

    def client_for(self, user_id):
        client = SimpleNamespace(table=lambda name: Query(self, user_id, name))

        def requeue(name, params):
            """Does what the functions in api.sql and hybrid_search.sql do."""
            if name == "hybrid_search":
                self.searches.append(params)
                session = params["p_session_id"]
                owned = any(
                    row["id"] == session and row["owner_id"] == user_id
                    for row in self.tables["sessions"]
                )
                chunks = self.matches.get(session, []) if owned else []
                return SimpleNamespace(execute=lambda: SimpleNamespace(data=chunks))
            assert name == "requeue_document"
            found = False
            for row in self.tables["documents"]:
                mine = row["id"] == params["p_document_id"] and row["owner_id"] == user_id
                if mine and row["status"] in ("ready", "failed"):
                    row.update(status="uploaded", error=None)
                    found = True
            return SimpleNamespace(execute=lambda: SimpleNamespace(data=found))

        client.rpc = requeue
        client.storage = SimpleNamespace(from_=lambda bucket: Bucket(self, user_id))
        client.auth = SimpleNamespace(
            get_user=lambda token: SimpleNamespace(
                user=SimpleNamespace(id=user_id, email=f"{user_id}@example.com")
            )
        )
        return client


class Bucket:
    def __init__(self, project, user_id):
        self.project, self.user_id = project, user_id

    def upload(self, path, data, options):
        if self.project.storage_error:
            raise self.project.storage_error
        assert path.startswith(f"{self.user_id}/"), "outside the user's folder"
        self.project.files.add(path)
        self.project.uploads[path] = (data, options)

    def create_signed_url(self, path, seconds, options):
        if self.project.storage_error:
            raise self.project.storage_error
        return {"signedURL": f"https://files.test/{path}?t={seconds}&download={options['download']}"}

    def remove(self, paths):
        if self.project.storage_error:
            raise self.project.storage_error
        self.project.calls.append(("remove", list(paths)))
        self.project.files -= {p for p in paths if p.startswith(f"{self.user_id}/")}


class Query:
    def __init__(self, project, user_id, table):
        self.project, self.user_id, self.table = project, user_id, table
        self.action, self.values, self.filters = "select", None, []
        self.sort, self.window, self.counted, self.head = None, None, False, False

    def select(self, columns, count=None, head=False):
        self.counted, self.head = count == "exact", head
        return self

    def insert(self, values):
        self.action, self.values = "insert", values
        return self

    def update(self, values):
        self.action, self.values = "update", values
        return self

    def delete(self):
        self.action = "delete"
        return self

    def eq(self, column, value):
        self.filters.append((column, value))
        return self

    def order(self, column, desc=False):
        self.sort = (column, desc)
        return self

    def limit(self, count):
        self.window = (0, count - 1)
        return self

    def range(self, start, end):
        self.window = (start, end)
        return self

    def execute(self):
        if self.action == "insert":
            if self.project.insert_error:
                raise self.project.insert_error
            # What the database fills in by itself
            defaults = {"status": "uploaded", "chunk_count": None, "error": None}
            values = {**(defaults if self.table == "documents" else {}), **self.values}
            row = self.project.add(self.table, self.user_id, **values)
            return SimpleNamespace(data=[dict(row)], count=None)
        rows = [
            row
            for row in self.project.tables[self.table]
            if row["owner_id"] == self.user_id
            and all(row.get(column) == value for column, value in self.filters)
        ]
        if self.action == "update":
            for row in rows:
                row.update(self.values)
        if self.action == "delete":
            self.project.calls.append(("delete", self.table))
            for row in rows:
                self.project.tables[self.table].remove(row)
        total = len(rows)
        if self.sort:
            rows = sorted(rows, key=lambda row: row[self.sort[0]], reverse=self.sort[1])
        if self.window:
            start, end = self.window
            if self.counted and start > total:
                raise APIError({"code": "PGRST103", "message": "Requested range not satisfiable"})
            rows = rows[start : end + 1]
        data = [] if self.head else [dict(row) for row in rows]
        return SimpleNamespace(data=data, count=total if self.counted else None)
