"""Unified multi-file benchmark regression tests."""

import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import read_job_results
from workbench.evaluation_coding import (
    reviewed_candidate,
    coding_candidate_metadata,
)
from workbench.evaluation_engine import run_prompt_jobs
from workbench.evaluation_multifile import (
    CASE_ID,
    read_bundle,
    format_bundle,
    extract_multifile_candidate,
)
from workbench.repository_model_profiles import PRIMARY_MODEL


ROOT = Path(__file__).resolve().parents[1]

CATALOG = json.loads(
    (ROOT / "workbench/evaluation_catalog.json")
    .read_text(encoding="utf-8")
)

CASE = next(
    case for case in CATALOG["cases"]
    if case["id"] == CASE_ID
)

JOB_ID = CASE_ID + ":r1:off"


class EvaluationMultifileTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.checkpoint = Path(temporary.name) / "checkpoint.sqlite3"

        self.plan = build_plan(
            ROOT, CATALOG, PRIMARY_MODEL, "standard"
        )

        self.sources = read_bundle(ROOT, CASE, "reference")

        self.response = {
            "response": format_bundle(self.sources),
            "done": True,
            "done_reason": "stop",
        }

        self.generate = Mock(return_value=self.response)

        self.runner = Mock()

        self.runner.run_reviewed_files.return_value = {
            "accepted": True,
            "passed": 12,
            "total_tests": 12,
        }

    def identity(self, model):
        return {
            "model": model,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        }

    def execute(self):
        return run_prompt_jobs(
            ROOT,
            CATALOG,
            self.plan,
            self.checkpoint,
            coding_only=True,
            coding_case=CASE_ID,
            identity=self.identity,
            generate=self.generate,
        )

    def stored_result(self):
        return next(
            row["result"]
            for row in read_job_results(self.checkpoint)
            if row["job_id"] == JOB_ID
        )

    def test_targeted_multifile_generation(self):
        result = self.execute()
        record = self.stored_result()

        self.assertEqual(result["progress"]["completed"], 1)
        self.assertEqual(result["progress"]["pending"], 12)
        self.assertEqual(record["quality_status"], "review_required")
        self.assertEqual(record["candidate_type"], "multi_file")
        self.assertFalse(record["candidate_executed"])
        self.assertEqual(len(record["source_sha256"]), 2)

        self.generate.assert_called_once()

    def test_reference_bundle_roundtrip(self):
        sources, hashes, manifest, parsing = (
            extract_multifile_candidate(self.response)
        )

        self.assertEqual(set(sources), set(self.sources))
        self.assertEqual(len(hashes), 2)
        self.assertEqual(len(manifest), 64)
        self.assertEqual(parsing, "strict")

    def test_wrong_approval_blocks_execution(self):
        self.execute()

        with self.assertRaises(ValueError):
            reviewed_candidate(
                ROOT,
                CATALOG,
                self.checkpoint,
                JOB_ID,
                "0" * 64,
                runner=self.runner,
            )

        self.runner.run_reviewed_files.assert_not_called()

    def test_correct_approval_routes_to_multifile_runner(self):
        self.execute()

        record = self.stored_result()

        report = reviewed_candidate(
            ROOT,
            CATALOG,
            self.checkpoint,
            JOB_ID,
            record["candidate_sha256"],
            runner=self.runner,
        )

        self.assertTrue(report["evaluation"]["accepted"])

        kwargs = self.runner.run_reviewed_files.call_args.kwargs

        self.assertEqual(len(kwargs["sources"]), 2)
        self.assertEqual(len(kwargs["expected_tests"]), 12)

        self.runner.run_reviewed.assert_not_called()

    def test_invalid_bundle(self):
        response = dict(
            self.response,
            response="Missing required source blocks.",
        )

        record = coding_candidate_metadata(response, CASE_ID)

        self.assertEqual(record["quality_status"], "invalid_candidate")
        self.assertFalse(record["candidate_executed"])

    def test_case_not_in_profile(self):
        quick = build_plan(
            ROOT, CATALOG, PRIMARY_MODEL, "quick"
        )

        with self.assertRaises(ValueError):
            run_prompt_jobs(
                ROOT,
                CATALOG,
                quick,
                self.checkpoint,
                coding_only=True,
                coding_case=CASE_ID,
                identity=self.identity,
                generate=self.generate,
            )

        self.generate.assert_not_called()

    def test_case_resume(self):
        self.execute()
        result = self.execute()

        self.assertEqual(self.generate.call_count, 1)

        self.assertEqual(
            result["stop_reason"],
            "no_supported_pending_jobs",
        )


if __name__ == "__main__":
    unittest.main()
