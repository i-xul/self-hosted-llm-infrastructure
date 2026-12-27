import hashlib
import subprocess
import tempfile
import unittest
from pathlib import Path

from workbench.repository_context import inspect_repository
from workbench.repository_test_runner import (
    DOCKER_IMAGE,
    build_docker_command,
    parse_test_count,
    safe_snapshot_path,
    stage_repository_snapshot,
)


class RepositoryTestRunnerTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)

    def test_unsafe_paths_rejected(self):
        for path in (
            "../secret.py",
            "/etc/passwd",
            ".git/config",
            "src/../../private.py",
            "C:/private.py",
            r"src\private.py",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    safe_snapshot_path(path)

    def test_docker_network_and_filesystem_isolation(self):
        command = build_docker_command(self.root, "fixture")

        self.assertIn("--read-only", command)
        self.assertIn("--pull=never", command)
        self.assertEqual(
            command[command.index("--network") + 1],
            "none",
        )

        mount = command[command.index("--mount") + 1]

        self.assertTrue(mount.endswith(",readonly"))
        self.assertIn("target=/workspace", mount)
        self.assertNotIn("--privileged", command)

    def test_docker_resource_limits(self):
        command = build_docker_command(self.root, "fixture")

        self.assertEqual(
            command[command.index("--memory") + 1],
            "512m",
        )
        self.assertEqual(
            command[command.index("--cpus") + 1],
            "2",
        )
        self.assertEqual(
            command[command.index("--pids-limit") + 1],
            "128",
        )
        self.assertEqual(
            command[command.index("--user") + 1],
            "65534:65534",
        )
        self.assertIn("no-new-privileges:true", command)
        self.assertIn(DOCKER_IMAGE, command)

    def test_parse_unittest_count(self):
        self.assertEqual(
            parse_test_count("Ran 42 tests in 0.1s\n\nOK"),
            42,
        )
        self.assertEqual(
            parse_test_count("Ran 1 test in 0.1s\n\nOK"),
            1,
        )
        self.assertEqual(parse_test_count("No output"), 0)

    def create_repository(self):
        repository = self.root / "repository"
        repository.mkdir()

        def run(*arguments):
            subprocess.run(
                ["git", "-C", str(repository), *arguments],
                check=True,
                capture_output=True,
                timeout=30,
            )

        run("init")
        (repository / "app.py").write_bytes(b"VALUE = 1\n")
        run("add", "--", "app.py")
        run(
            "-c", "user.name=Workbench Test",
            "-c", "user.email=test@example.invalid",
            "commit", "-m", "Create fixture",
        )

        return repository

    def test_snapshot_identity_and_metadata_exclusion(self):
        repository = self.create_repository()
        revision = inspect_repository(repository)["revision"]
        destination = self.root / "snapshot"

        result = stage_repository_snapshot(
            repository,
            revision=revision,
            destination=destination,
        )

        self.assertEqual(result["file_count"], 1)
        self.assertFalse((destination / ".git").exists())

        source = (destination / "app.py").read_bytes()
        self.assertEqual(source, b"VALUE = 1\n")

        self.assertEqual(
            result["files"]["app.py"],
            hashlib.sha256(source).hexdigest(),
        )

    def test_dirty_worktree_rejected(self):
        repository = self.create_repository()
        revision = inspect_repository(repository)["revision"]

        (repository / "app.py").write_bytes(b"VALUE = 99\n")

        with self.assertRaises(ValueError):
            stage_repository_snapshot(
                repository,
                revision=revision,
                destination=self.root / "snapshot",
            )


if __name__ == "__main__":
    unittest.main()
