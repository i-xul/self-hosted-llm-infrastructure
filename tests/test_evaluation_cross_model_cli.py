"""Regression tests for the cross-model comparison CLI."""

import contextlib
import copy
import io
import json
import math
import subprocess
import sys
import tempfile
import unittest

from pathlib import Path
from unittest import mock


from workbench import evaluation_cross_model_cli as candidate
from workbench.evaluation_cross_model import compare_model_reports


def job(name, speed, seconds, tokens):
    return {
        "job_id": name,
        "status": "completed",
        "answer_complete": True,
        "generation_speed": speed,
        "client_seconds": seconds,
        "generated_tokens": tokens,
    }


def report(model, jobs):
    return {
        "schema_version": 1,
        "model": model,
        "profile": "quick",
        "catalog_sha256": "a" * 64,
        "dataset_kind": "live",
        "jobs": jobs,
    }


class CrossModelCLITests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.root = Path(self.temp.name)

        self.left = self.root / "left.json"
        self.right = self.root / "right.json"

        self.json_output = self.root / "comparison.json"
        self.md_output = self.root / "comparison.md"

        self.left_report = report(
            "left-model",
            [
                job("shared", 10, 4, 100),
                job("left-only", 20, 2, 50),
            ],
        )

        self.right_report = report(
            "right-model",
            [
                job("shared", 15, 5, 120),
                job("right-only", 25, 3, 80),
            ],
        )

        self.write_inputs()

    def write_inputs(self):
        self.left.write_text(
            json.dumps(self.left_report),
            encoding="utf-8",
        )

        self.right.write_text(
            json.dumps(self.right_report),
            encoding="utf-8",
        )

    def invoke(self):
        stdout = io.StringIO()
        stderr = io.StringIO()

        argv = [
            "--left", str(self.left),
            "--right", str(self.right),
            "--json-output", str(self.json_output),
            "--markdown-output", str(self.md_output),
        ]

        with (
            contextlib.redirect_stdout(stdout),
            contextlib.redirect_stderr(stderr),
        ):
            code = candidate.main(argv)

        return code, stdout.getvalue(), stderr.getvalue()

    def assert_rejected(self):
        code, _, error = self.invoke()

        self.assertIsInstance(code, int)
        self.assertNotEqual(code, 0)
        self.assertTrue(error.strip())

    def assert_no_outputs(self):
        self.assertFalse(self.json_output.exists())
        self.assertFalse(self.md_output.exists())

    def test_successful_comparison(self):
        code, _, _ = self.invoke()

        self.assertEqual(code, 0)
        self.assertTrue(self.json_output.is_file())
        self.assertTrue(self.md_output.is_file())

    def test_exact_json_result(self):
        code, _, _ = self.invoke()

        self.assertEqual(code, 0)

        actual = json.loads(
            self.json_output.read_text(encoding="utf-8")
        )

        expected = compare_model_reports(
            self.left_report,
            self.right_report,
        )

        self.assertEqual(actual, expected)

    def test_delegates_to_existing_module(self):
        with mock.patch.object(
            candidate,
            "compare_model_reports",
            wraps=compare_model_reports,
        ) as dependency_call:

            code, _, _ = self.invoke()

        self.assertEqual(code, 0)

        dependency_call.assert_called_once_with(
            self.left_report,
            self.right_report,
        )

    def test_markdown_content(self):
        code, _, _ = self.invoke()

        self.assertEqual(code, 0)

        markdown = self.md_output.read_text(
            encoding="utf-8"
        )

        for value in (
            "left-model",
            "right-model",
            "quick",
            "live",
            "generation_speed",
            "client_seconds",
            "generated_tokens",
        ):
            self.assertIn(value, markdown)

        self.assertIn("|", markdown)
        self.assertIn("#", markdown)

    def test_unavailable_metrics(self):
        self.left_report["jobs"][0][
            "generation_speed"
        ] = None

        self.write_inputs()

        code, _, _ = self.invoke()

        self.assertEqual(code, 0)

        actual = json.loads(
            self.json_output.read_text(encoding="utf-8")
        )

        metric = actual["metrics"]["generation_speed"]

        self.assertEqual(metric["pairs"], 0)
        self.assertIsNone(metric["left_mean"])
        self.assertIsNone(metric["delta"])

        self.assertIn(
            "N/A",
            self.md_output.read_text(encoding="utf-8"),
        )

    def test_inputs_unchanged(self):
        before_left = self.left.read_bytes()
        before_right = self.right.read_bytes()

        code, _, _ = self.invoke()

        self.assertEqual(code, 0)
        self.assertEqual(self.left.read_bytes(), before_left)
        self.assertEqual(self.right.read_bytes(), before_right)

    def test_invalid_json(self):
        self.left.write_text(
            "{invalid json",
            encoding="utf-8",
        )

        self.assert_rejected()
        self.assert_no_outputs()

    def test_nonstandard_json_constants(self):
        self.left_report["jobs"][0][
            "generation_speed"
        ] = math.nan

        self.write_inputs()

        self.assert_rejected()
        self.assert_no_outputs()

    def test_missing_input(self):
        self.left.unlink()

        self.assert_rejected()
        self.assert_no_outputs()

    def test_incompatible_reports(self):
        self.right_report["profile"] = "full"

        self.write_inputs()

        self.assert_rejected()
        self.assert_no_outputs()

    def test_existing_json_preserved(self):
        original = b"existing JSON output"

        self.json_output.write_bytes(original)

        self.assert_rejected()

        self.assertEqual(
            self.json_output.read_bytes(),
            original,
        )

        self.assertFalse(self.md_output.exists())

    def test_existing_markdown_preserved(self):
        original = b"existing Markdown output"

        self.md_output.write_bytes(original)

        self.assert_rejected()

        self.assertEqual(
            self.md_output.read_bytes(),
            original,
        )

        self.assertFalse(self.json_output.exists())

    def test_identical_output_paths(self):
        self.md_output = self.json_output

        self.assert_rejected()
        self.assert_no_outputs()

    def test_output_cannot_overwrite_input(self):
        original = self.left.read_bytes()

        self.json_output = self.left

        self.assert_rejected()

        self.assertEqual(
            self.left.read_bytes(),
            original,
        )

        self.assertFalse(self.md_output.exists())

    def test_missing_output_parent(self):
        self.md_output = (
            self.root / "missing" / "comparison.md"
        )

        self.assert_rejected()
        self.assert_no_outputs()
        self.assertFalse(self.md_output.parent.exists())

    def test_required_json_output(self):
        argv = [
            "--left", str(self.left),
            "--right", str(self.right),
            "--markdown-output", str(self.md_output),
        ]

        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = candidate.main(argv)

        self.assertIsInstance(code, int)
        self.assertNotEqual(code, 0)
        self.assertIn("--json-output", stderr.getvalue())
        self.assert_no_outputs()

    def test_required_markdown_output(self):
        argv = [
            "--left", str(self.left),
            "--right", str(self.right),
            "--json-output", str(self.json_output),
        ]

        stderr = io.StringIO()

        with contextlib.redirect_stderr(stderr):
            code = candidate.main(argv)

        self.assertIsInstance(code, int)
        self.assertNotEqual(code, 0)
        self.assertIn("--markdown-output", stderr.getvalue())
        self.assert_no_outputs()

    def test_module_entrypoint(self):
        result = subprocess.run(
            [
                sys.executable,
                "-m",
                "workbench.evaluation_cross_model_cli",
                "--left", str(self.left),
                "--right", str(self.right),
                "--json-output", str(self.json_output),
                "--markdown-output", str(self.md_output),
            ],
            cwd=Path(__file__).resolve().parents[1],
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=30,
        )

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.json_output.is_file())
        self.assertTrue(self.md_output.is_file())

        actual = json.loads(
            self.json_output.read_text(encoding="utf-8")
        )

        expected = compare_model_reports(
            self.left_report,
            self.right_report,
        )

        self.assertEqual(actual, expected)


class _PartialWriteFailure:

    def __init__(self, stream):
        self.stream = stream

    def write(self, text):
        self.stream.write(text[:8])
        self.stream.flush()
        raise OSError("Simulated partial write failure")

    def __enter__(self):
        self.stream.__enter__()
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return self.stream.__exit__(
            exc_type, exc_value, traceback
        )

    def __getattr__(self, name):
        return getattr(self.stream, name)


def _assert_partial_write_rollback(self, target):

    original_open = Path.open

    opened = []

    @contextlib.contextmanager
    def failing_context(stream):

        with stream:
            yield _PartialWriteFailure(stream)

    def injected_open(path, mode="r", *args, **kwargs):

        stream = original_open(path, mode, *args, **kwargs)

        if path == target and "x" in mode:

            opened.append(str(path))

            return _PartialWriteFailure(stream)

        return stream

    with mock.patch.object(
        Path,
        "open",
        new=injected_open,
    ):
        self.assert_rejected()

    self.assertTrue(opened, "Write failure was not injected")

    self.assert_no_outputs()


def test_extra_partial_json_write_rollback(self):

    _assert_partial_write_rollback(
        self,
        self.json_output,
    )


def test_extra_partial_markdown_write_rollback(self):

    _assert_partial_write_rollback(
        self,
        self.md_output,
    )


def test_extra_concurrent_output_preserved(self):

    original_open = Path.open
    marker = "created by another process"
    injected = []

    def competing_open(path, mode="r", *args, **kwargs):

        if path == self.md_output and "x" in mode and not injected:

            with original_open(
                path,
                "x",
                encoding="utf-8",
            ) as file:
                file.write(marker)

            injected.append(True)

        return original_open(
            path,
            mode,
            *args,
            **kwargs,
        )

    with mock.patch.object(
        Path,
        "open",
        new=competing_open,
    ):
        self.assert_rejected()

    self.assertTrue(injected)

    self.assertFalse(self.json_output.exists())

    self.assertEqual(
        self.md_output.read_text(encoding="utf-8"),
        marker,
    )


def test_extra_nonfinite_json_output_rejected(self):

    result = compare_model_reports(
        self.left_report,
        self.right_report,
    )

    result["metrics"]["generation_speed"]["left_mean"] = (
        float("nan")
    )

    with mock.patch.object(
        candidate,
        "compare_model_reports",
        return_value=result,
    ):
        self.assert_rejected()

    self.assert_no_outputs()


CrossModelCLITests.test_extra_partial_json_write_rollback = (
    test_extra_partial_json_write_rollback
)

CrossModelCLITests.test_extra_partial_markdown_write_rollback = (
    test_extra_partial_markdown_write_rollback
)

CrossModelCLITests.test_extra_concurrent_output_preserved = (
    test_extra_concurrent_output_preserved
)

CrossModelCLITests.test_extra_nonfinite_json_output_rejected = (
    test_extra_nonfinite_json_output_rejected
)
