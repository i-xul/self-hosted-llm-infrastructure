"""Tests for unified coding candidate generation and approval."""

import hashlib
import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import read_job_results
from workbench.evaluation_coding import (
    build_coding_prompt,
    coding_candidate_metadata,
    reviewed_candidate,
    supports_coding_case,
)
from workbench.evaluation_engine import run_prompt_jobs
from workbench.repository_model_profiles import PRIMARY_MODEL


ROOT = Path(__file__).resolve().parents[1]

CATALOG = json.loads(
    (ROOT / "workbench/evaluation_catalog.json")
    .read_text(encoding="utf-8")
)

JOB_ID = "coding:service-config-validation:r1:off"


class EvaluationCodingTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.checkpoint = Path(temporary.name) / "checkpoint.sqlite3"

        self.plan = build_plan(
            ROOT,
            CATALOG,
            PRIMARY_MODEL,
            "quick",
        )

        self.identity = Mock(return_value={
            "model": PRIMARY_MODEL,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        })

        self.source = "def parse_service_config(text):\n    return {}\n"

        self.generate = Mock(return_value={
            "response": self.source,
            "done": True,
            "done_reason": "stop",
        })

        self.runner = Mock()

        self.runner.run_reviewed.return_value = {
            "accepted": False,
            "total_tests": 15,
            "passed": 0,
            "failed": 15,
            "errors": 0,
        }

    def generate_candidate(self):
        result = run_prompt_jobs(
            ROOT,
            CATALOG,
            self.plan,
            self.checkpoint,
            coding_only=True,
            identity=self.identity,
            generate=self.generate,
        )

        record = next(
            row["result"]
            for row in read_job_results(self.checkpoint)
            if row["job_id"] == JOB_ID
        )

        return result, record

    def test_coding_generation(self):
        result, record = self.generate_candidate()

        self.assertEqual(result["progress"]["completed"], 1)
        self.assertEqual(result["progress"]["pending"], 3)
        self.assertEqual(record["quality_status"], "review_required")
        self.assertFalse(record["candidate_executed"])

        expected = hashlib.sha256(self.source.encode()).hexdigest()

        self.assertEqual(record["candidate_sha256"], expected)

    def test_approval_hash_mismatch(self):
        self.generate_candidate()

        with self.assertRaises(ValueError):
            reviewed_candidate(
                ROOT,
                CATALOG,
                self.checkpoint,
                JOB_ID,
                "0" * 64,
                runner=self.runner,
            )

        self.runner.run_reviewed.assert_not_called()

    def test_approved_candidate_uses_acceptance_runner(self):
        _, record = self.generate_candidate()

        report = reviewed_candidate(
            ROOT,
            CATALOG,
            self.checkpoint,
            JOB_ID,
            record["candidate_sha256"],
            runner=self.runner,
        )

        self.runner.run_reviewed.assert_called_once()

        kwargs = self.runner.run_reviewed.call_args.kwargs

        self.assertEqual(kwargs["candidate"], self.source.encode())
        self.assertEqual(len(kwargs["expected_tests"]), 15)

        self.assertTrue(report["candidate_executed"])
        self.assertEqual(report["evaluation"]["total_tests"], 15)

    def test_invalid_source_not_approved(self):
        self.generate.return_value["response"] = "def invalid(:"

        _, record = self.generate_candidate()

        self.assertEqual(record["quality_status"], "invalid_candidate")
        self.assertIsNone(record["candidate_sha256"])

        with self.assertRaises(RuntimeError):
            reviewed_candidate(
                ROOT,
                CATALOG,
                self.checkpoint,
                JOB_ID,
                "a" * 64,
                runner=self.runner,
            )

        self.runner.run_reviewed.assert_not_called()

    def test_incomplete_response_not_reviewable(self):
        response = {
            "response": self.source,
            "done": True,
            "done_reason": "length",
        }

        metadata = coding_candidate_metadata(response)

        self.assertEqual(metadata["quality_status"], "invalid_candidate")
        self.assertFalse(metadata["candidate_executed"])

    def test_supported_single_file_tasks(self):
        for case in CATALOG["cases"]:
            if supports_coding_case(case["id"]):
                prompt = build_coding_prompt(ROOT, case)

                self.assertIn("STARTER", prompt)
                self.assertIn("REQUIREMENTS:", prompt)

        self.assertTrue(
            supports_coding_case("coding:service-health-report")
        )

    def test_resume_does_not_regenerate_candidate(self):
        self.generate_candidate()
        result, _ = self.generate_candidate()

        self.assertEqual(self.generate.call_count, 1)
        self.assertEqual(result["progress"]["completed"], 1)

        self.assertEqual(
            result["stop_reason"],
            "no_supported_pending_jobs",
        )


if __name__ == "__main__":
    unittest.main()
