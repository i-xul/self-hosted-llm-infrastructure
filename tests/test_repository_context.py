import subprocess
import tempfile
import unittest
from pathlib import Path

from workbench.repository_context import (
    classify_file,
    inspect_repository,
    read_committed_document,
)


class RepositoryContextTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        def run(*arguments):
            subprocess.run(
                ["git", "-C", str(self.root), *arguments],
                check=True,
                capture_output=True,
                timeout=30,
            )

        run("init")

        (self.root / "README.md").write_bytes(b"Original documentation\n")
        (self.root / "app.py").write_bytes(b"VALUE = 1\n")

        run("add", "--", "README.md", "app.py")

        run(
            "-c", "user.name=Workbench Test",
            "-c", "user.email=test@example.invalid",
            "commit", "-m", "Create test fixture",
        )

    def test_file_classification(self):
        self.assertEqual(classify_file("src/app.py"), "python")
        self.assertEqual(classify_file("tests/test_app.py"), "test")
        self.assertEqual(classify_file("docs/README.md"), "documentation")

    def test_inspect_repository(self):
        result = inspect_repository(self.root)

        self.assertEqual(result["file_count"], 2)
        self.assertEqual(result["category_counts"]["python"], 1)
        self.assertEqual(result["category_counts"]["documentation"], 1)

    def test_untracked_files_excluded(self):
        (self.root / "private.txt").write_text("Local-only data")

        result = inspect_repository(self.root)

        self.assertEqual(result["file_count"], 2)

    def test_read_committed_document(self):
        inventory = inspect_repository(self.root)

        (self.root / "README.md").write_text("Uncommitted change")

        content = read_committed_document(
            self.root, inventory, "README.md"
        )

        self.assertEqual(content, "Original documentation\n")

    def test_non_document_rejected(self):
        inventory = inspect_repository(self.root)

        with self.assertRaises(ValueError):
            read_committed_document(
                self.root, inventory, "app.py"
            )

    def test_oversized_document_rejected(self):
        inventory = inspect_repository(self.root)

        with self.assertRaises(ValueError):
            read_committed_document(
                self.root, inventory, "README.md", max_bytes=1
            )
