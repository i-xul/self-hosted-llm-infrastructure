import subprocess
import tempfile
import unittest
from pathlib import Path

from workbench.repository_context import git, inspect_repository
from workbench.repository_worktree import (
    create_worktree,
    repository_status,
)


class RepositoryWorktreeTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.root = Path(temporary.name)
        self.repository = self.root / "repository"
        self.repository.mkdir()

        self.destination = self.root / "worktree"

        def run(*arguments):
            subprocess.run(
                ["git", "-C", str(self.repository), *arguments],
                check=True,
                capture_output=True,
                timeout=30,
            )

        run("init")

        (self.repository / "app.py").write_bytes(
            b"VALUE = 1\n"
        )

        run("add", "--", "app.py")

        run(
            "-c", "user.name=Workbench Test",
            "-c", "user.email=test@example.invalid",
            "commit", "-m", "Create worktree fixture",
        )

        self.revision = inspect_repository(
            self.repository
        )["revision"]

    def create(self, **kwargs):
        options = {
            "revision": self.revision,
            "destination": self.destination,
        }

        options.update(kwargs)

        return create_worktree(
            self.repository,
            **options,
        )

    def test_create_detached_worktree(self):
        result = self.create()

        self.assertTrue(result["detached"])
        self.assertTrue(result["clean"])
        self.assertEqual(result["revision"], self.revision)

        self.assertEqual(
            git(
                self.destination,
                "rev-parse",
                "--abbrev-ref",
                "HEAD",
            ).strip(),
            b"HEAD",
        )

        self.assertEqual(
            repository_status(self.destination),
            b"",
        )

    def test_worktree_changes_preserve_original(self):
        self.create()

        (self.destination / "app.py").write_text(
            "VALUE = 99\n",
            encoding="utf-8",
        )

        self.assertEqual(
            (self.repository / "app.py").read_text(
                encoding="utf-8"
            ),
            "VALUE = 1\n",
        )

        self.assertEqual(
            repository_status(self.repository),
            b"",
        )

        self.assertTrue(
            repository_status(self.destination)
        )

        self.assertIn(
            b"VALUE = 99",
            git(self.destination, "diff", "--", "app.py"),
        )

    def test_dirty_source_checkout_preserved(self):
        source = self.repository / "app.py"
        source.write_bytes(b"VALUE = 50\n")

        before = repository_status(self.repository)

        self.create()

        self.assertEqual(
            source.read_bytes(),
            b"VALUE = 50\n",
        )

        self.assertEqual(
            (self.destination / "app.py").read_text(
                encoding="utf-8"
            ),
            "VALUE = 1\n",
        )

        self.assertEqual(
            repository_status(self.repository),
            before,
        )

    def test_wrong_revision_rejected(self):
        with self.assertRaises(ValueError):
            self.create(revision="0" * 40)

        self.assertFalse(self.destination.exists())

    def test_existing_destination_rejected(self):
        self.destination.mkdir()

        with self.assertRaises(ValueError):
            self.create()

    def test_nested_destination_rejected(self):
        with self.assertRaises(ValueError):
            self.create(
                destination=self.repository / "worktree"
            )


if __name__ == "__main__":
    unittest.main()
