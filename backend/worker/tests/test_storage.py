import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from worker import storage

OWNER = "11111111-1111-1111-1111-111111111111"
DOC = "22222222-2222-2222-2222-222222222222"


class DownloadDocumentTest(unittest.TestCase):
    def setUp(self):
        self.client = MagicMock()
        self.client.storage.from_.return_value.download.return_value = b"data"
        patcher = patch.object(storage, "get_client", return_value=self.client)
        patcher.start()
        self.addCleanup(patcher.stop)
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name) / "downloads"

    def download(self, file_name, **changes):
        doc = {"id": DOC, "owner_id": OWNER, "file_name": file_name, **changes}
        return storage.download_document(doc, self.folder)

    def test_builds_storage_path_and_extension(self):
        path = self.download("Report.PDF")
        self.assertEqual(path, self.folder / f"{DOC}.pdf")
        self.assertEqual(path.read_bytes(), b"data")
        self.client.storage.from_.assert_called_with("documents")
        self.client.storage.from_.return_value.download.assert_called_with(f"{OWNER}/{DOC}")

    def test_ignores_folders_in_the_file_name(self):
        self.assertEqual(self.download("../../x.pdf"), self.folder / f"{DOC}.pdf")

    def test_rejects_other_types(self):
        for name in ("x.exe", "noextension", "x.pdf/../../y.sh"):
            with self.assertRaises(ValueError):
                self.download(name)
        self.client.storage.from_.return_value.download.assert_not_called()

    def test_rejects_ids_that_are_not_uuids(self):
        with self.assertRaises(ValueError):
            self.download("x.pdf", id="../../escape")


if __name__ == "__main__":
    unittest.main()
