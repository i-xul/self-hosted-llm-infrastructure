"""Tests for checkpoint-driven evaluation execution."""

import json
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock

from workbench.evaluation_catalog import build_plan
from workbench.evaluation_checkpoint import (
    checkpoint_summary,
    read_job_results,
)
from workbench.evaluation_engine import run_prompt_jobs
from workbench.repository_model_profiles import PRIMARY_MODEL
from workbench.resource_admission import ResourceAdmissionError


ROOT = Path(__file__).resolve().parents[1]


class EvaluationEngineTests(unittest.TestCase):

    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        self.checkpoint = (
            Path(temporary.name) / "checkpoint.sqlite3"
        )

        self.catalog = json.loads(
            (ROOT / "workbench/evaluation_catalog.json")
            .read_text(encoding="utf-8")
        )

        self.plan = build_plan(
            ROOT,
            self.catalog,
            PRIMARY_MODEL,
            "quick",
        )

        self.identity = Mock(return_value={
            "model": PRIMARY_MODEL,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        })

        self.generate = Mock(return_value={
            "response": "Simulated answer.",
            "done": True,
            "done_reason": "stop",
            "eval_count": 4,
        })

    def execute(self, max_jobs=1):
        return run_prompt_jobs(
            ROOT,
            self.catalog,
            self.plan,
            self.checkpoint,
            max_jobs=max_jobs,
            identity=self.identity,
            generate=self.generate,
        )

    def test_single_job_execution(self):
        result = self.execute()

        self.assertEqual(result["progress"]["completed"], 1)
        self.assertEqual(result["progress"]["pending"], 3)
        self.assertEqual(self.generate.call_count, 1)

        records = read_job_results(self.checkpoint)
        finished = [
            row for row in records
            if row["status"] == "completed"
        ]

        self.assertTrue(finished[0]["result"]["answer_complete"])

        self.assertEqual(
            finished[0]["result"]["quality_status"],
            "manual_review_required",
        )

    def test_resume_does_not_repeat_completed_jobs(self):
        self.execute()
        result = self.execute()

        self.assertFalse(result["checkpoint_created"])
        self.assertEqual(result["progress"]["completed"], 2)
        self.assertEqual(self.generate.call_count, 2)

    def test_coding_jobs_remain_pending(self):
        result = self.execute(max_jobs=10)

        self.assertEqual(result["progress"]["completed"], 3)
        self.assertEqual(result["progress"]["pending"], 1)

        self.assertEqual(
            result["stop_reason"],
            "no_supported_pending_jobs",
        )

        self.assertEqual(self.generate.call_count, 3)

    def test_changed_model_identity_blocks_resume(self):
        self.execute()

        self.identity.return_value = {
            "model": PRIMARY_MODEL,
            "digest": "b" * 64,
            "ollama_version": "test-version",
        }

        with self.assertRaises((RuntimeError, ValueError)):
            self.execute()

        self.assertEqual(self.generate.call_count, 1)

    def test_resource_block_keeps_job_pending(self):
        self.generate.side_effect = ResourceAdmissionError(
            "Insufficient memory."
        )

        result = self.execute()

        self.assertEqual(result["stop_reason"], "resource_blocked")
        self.assertEqual(result["progress"]["pending"], 4)
        self.assertEqual(result["progress"]["running"], 0)

    def test_generation_failure_is_recorded(self):
        self.generate.side_effect = RuntimeError("API failure.")

        result = self.execute()

        self.assertEqual(result["stop_reason"], "execution_failed")
        self.assertEqual(result["progress"]["failed"], 1)
        self.assertEqual(result["progress"]["pending"], 3)

    def test_truncated_response_is_not_complete(self):
        self.generate.return_value["done_reason"] = "length"

        self.execute()

        records = read_job_results(self.checkpoint)
        finished = [
            row for row in records
            if row["status"] == "completed"
        ]

        self.assertFalse(
            finished[0]["result"]["answer_complete"]
        )

    def test_invalid_job_limit(self):
        with self.assertRaises(ValueError):
            self.execute(max_jobs=0)

        self.generate.assert_not_called()
        self.assertFalse(self.checkpoint.exists())


if __name__ == "__main__":
    unittest.main()
