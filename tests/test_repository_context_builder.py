import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

from workbench.repository_context import inspect_repository
from workbench.repository_context_builder import (
    build_repository_context,
    serialize_context,
)


class RepositoryContextBuilderTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

        def run(*arguments):
            subprocess.run(
                ["git", "-C", str(self.root), *arguments],
                check=True,
                capture_output=True,
                timeout=30,
            )

        run("init")

        (self.root / "app.py").write_bytes(b"VALUE = 1\n")
        (self.root / "test_app.py").write_bytes(
            b"import app\n"
        )
        (self.root / "README.md").write_bytes(
            b"Test repository\n"
        )
        (self.root / "config.json").write_bytes(b"{}")

        run(
            "add", "--",
            "app.py", "test_app.py",
            "README.md", "config.json",
        )

        run(
            "-c", "user.name=Workbench Test",
            "-c", "user.email=test@example.invalid",
            "commit", "-m", "Create context fixture",
        )

        self.revision = inspect_repository(
            self.root
        )["revision"]

    def build(self, paths=("app.py",), **kwargs):
        options = {
            "revision": self.revision,
            "task": "Review application tests.",
            "selected_paths": paths,
        }
        options.update(kwargs)

        return build_repository_context(
            self.root,
            **options,
        )

    def test_selected_files_and_hashes(self):
        context = self.build(("app.py", "test_app.py"))

        self.assertEqual(len(context["files"]), 2)
        self.assertEqual(context["revision"], self.revision)

        source = context["files"][0]

        self.assertEqual(source["path"], "app.py")
        self.assertEqual(source["content"], "VALUE = 1\n")
        self.assertEqual(
            source["sha256"],
            hashlib.sha256(b"VALUE = 1\n").hexdigest(),
        )

    def test_committed_content_only(self):
        (self.root / "app.py").write_bytes(b"VALUE = 99\n")

        context = self.build()

        self.assertEqual(
            context["files"][0]["content"],
            "VALUE = 1\n",
        )

    def test_untracked_file_rejected(self):
        (self.root / "local.py").write_bytes(b"SECRET = 1\n")

        with self.assertRaises(ValueError):
            self.build(("local.py",))

    def test_configuration_rejected(self):
        with self.assertRaises(ValueError):
            self.build(("config.json",))

    def test_revision_mismatch_rejected(self):
        with self.assertRaises(ValueError):
            self.build(revision="0" * 40)

    def test_duplicate_paths_rejected(self):
        with self.assertRaises(ValueError):
            self.build(("app.py", "app.py"))

    def test_individual_file_limit(self):
        with self.assertRaises(ValueError):
            self.build(max_file_bytes=1)

    def test_total_context_limit(self):
        context = self.build()
        size = len(serialize_context(context))

        self.assertEqual(
            self.build(max_context_bytes=size),
            context,
        )

        with self.assertRaises(ValueError):
            self.build(max_context_bytes=size - 1)


if __name__ == "__main__":
    unittest.main()
