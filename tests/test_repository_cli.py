import contextlib
import io
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from workbench.repository_cli import (
    build_parser,
    main,
    save_new,
    verify_external_output,
)


class RepositoryCLITests(unittest.TestCase):

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)

    def test_inspect_command(self):
        args = build_parser().parse_args([
            "inspect",
            "--repository", "example",
            "--output", "inventory.json",
        ])

        self.assertEqual(args.command, "inspect")

    def test_context_requires_explicit_selection(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                build_parser().parse_args([
                    "context",
                    "--repository", "example",
                    "--revision", "revision",
                    "--task-file", "task.md",
                    "--output", "context.json",
                ])

    def test_accept_requires_explicit_approval(self):
        with contextlib.redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                build_parser().parse_args([
                    "accept",
                    "--receipt", "receipt",
                    "--candidate-path", "tests/test_example.py",
                    "--worktree-manifest", "worktree.json",
                    "--baseline-dir", "baseline",
                    "--expected-tests", "expected.json",
                    "--output", "acceptance",
                ])

    def test_quality_supports_pending_evidence(self):
        args = build_parser().parse_args([
            "quality",
            "--acceptance-dir", "acceptance",
            "--baseline-dir", "baseline",
            "--expected-tests", "expected.json",
            "--output", "decision.json",
        ])

        self.assertIsNone(args.evidence_dir)
        self.assertIsNone(args.expected_mutations)

    def test_existing_output_cannot_be_overwritten(self):
        path = self.root / "result.json"

        save_new(path, {"original": True})

        with self.assertRaises(FileExistsError):
            save_new(path, {"original": False})

        self.assertEqual(
            json.loads(path.read_text(encoding="utf-8")),
            {"original": True},
        )

    def test_repository_output_rejected(self):
        repository = self.root / "repository"

        with self.assertRaises(ValueError):
            verify_external_output(
                repository / "output.json",
                repository,
            )

    def test_inspect_dispatch(self):
        repository = self.root / "repository"
        output = self.root / "inventory.json"

        with patch(
            "workbench.repository_cli.inspect_repository",
            return_value={
                "repository": "example",
                "revision": "revision",
            },
        ) as inspect:

            with contextlib.redirect_stdout(io.StringIO()):
                code = main([
                    "inspect",
                    "--repository", str(repository),
                    "--output", str(output),
                ])

        self.assertEqual(code, 0)
        self.assertTrue(output.exists())
        inspect.assert_called_once()

    def test_invalid_operation_returns_failure(self):
        output = self.root / "inventory.json"

        with patch(
            "workbench.repository_cli.inspect_repository",
            side_effect=ValueError("Invalid repository"),
        ):
            with contextlib.redirect_stderr(io.StringIO()):
                code = main([
                    "inspect",
                    "--repository", str(self.root / "missing"),
                    "--output", str(output),
                ])

        self.assertEqual(code, 1)
        self.assertFalse(output.exists())


if __name__ == "__main__":
    unittest.main()
