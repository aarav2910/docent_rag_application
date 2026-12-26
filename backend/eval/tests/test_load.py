"""Loading, with a throwaway database and no call to OpenAI."""

import io
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pgserver
from pydantic import SecretStr

from eval import config, database, load
from worker import db


class Page:
    def __init__(self, text):
        self.text = text

    def extract_text(self):
        return self.text


class LoadTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        pages = [Page("Sick leave is ten days."), Page("  "), Page("Parking is free.\x00\ud800")]
        reader = type("Reader", (), {"pages": pages})
        self.embedded = []
        # A space in the path, as in this project's own
        path = Path(folder.name) / "a folder" / "db"
        # Stops the server before its folder is removed
        self.addCleanup(lambda: path.exists() and pgserver.get_server(path).cleanup())

        def fake_embed(texts, key):
            self.embedded += texts
            return np.full((len(texts), 384), 0.5, np.float32)

        for patcher in (
            patch.object(config, "DATABASE", path),
            patch.object(load, "PdfReader", lambda path: reader),
            patch.object(load, "embed", fake_embed),
            patch.object(database, "openai_api_key", lambda: SecretStr("sk-test")),
            patch.dict("os.environ"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)

    def run_load(self, **options):
        with redirect_stdout(io.StringIO()):
            return load.load(["2401.00001v2"], **{"reload": False, "yes": True, **options})

    def rows(self, query):
        with db.connect() as conn:
            return conn.execute(query).fetchall()

    def test_loads_once_keeps_pages_and_reloads(self):
        database.start()
        database.create_session()

        self.run_load()
        self.run_load()  # already loaded, so nothing is embedded again

        self.assertEqual(len(self.embedded), 1)
        self.assertTrue(self.embedded[0].startswith("2401.00001v2\n"))
        self.assertEqual(self.rows("select page_start, page_end from chunks"), [(1, 3)])
        self.assertEqual(
            self.rows("select status, file_name from documents"), [("ready", "2401.00001v2.pdf")]
        )

        self.run_load(reload=True)

        self.assertEqual(len(self.embedded), 2)
        self.assertEqual(self.rows("select count(*) from chunks"), [(1,)])

    def test_nothing_is_embedded_without_a_yes(self):
        database.start()
        database.create_session()

        with patch("builtins.input", return_value=""):
            self.assertFalse(self.run_load(yes=False))

        self.assertEqual(self.embedded, [])


if __name__ == "__main__":
    unittest.main()
