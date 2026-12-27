"""Persistent evaluation checkpoint tests."""

import tempfile
import unittest
from pathlib import Path

from workbench.evaluation_checkpoint import (
    checkpoint_summary,
    claim_next_job,
    finish_job,
    initialize_checkpoint,
    read_job_results,
    recover_interrupted_jobs,
)


class EvaluationCheckpointTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.path = Path(self.temp.name) / "checkpoint.sqlite3"

        self.plan = {
            "model": "test-model",
            "profile": "quick",
            "jobs": [
                {"job_id": "first"},
                {"job_id": "second"},
            ],
        }

        initialize_checkpoint(self.path, self.plan)

    def test_initial_checkpoint(self):
        summary = checkpoint_summary(self.path)

        self.assertEqual(summary["pending"], 2)
        self.assertEqual(summary["completed"], 0)

    def test_existing_checkpoint_reopened(self):
        self.assertFalse(
            initialize_checkpoint(self.path, self.plan)
        )

    def test_different_plan_rejected(self):
        modified = dict(self.plan, model="other-model")

        with self.assertRaises(RuntimeError):
            initialize_checkpoint(self.path, modified)

    def test_completed_job_not_repeated(self):
        job = claim_next_job(self.path)

        finish_job(
            self.path,
            job["job_id"],
            {"response": "test"},
        )

        initialize_checkpoint(self.path, self.plan)

        self.assertEqual(
            claim_next_job(self.path)["job_id"],
            "second",
        )

    def test_interrupted_job_recovered(self):
        claim_next_job(self.path)

        with self.assertRaises(RuntimeError):
            claim_next_job(self.path)

        self.assertEqual(
            recover_interrupted_jobs(
                self.path,
                confirmed_idle=True,
            ),
            1,
        )

        self.assertEqual(
            claim_next_job(self.path)["job_id"],
            "first",
        )

        self.assertEqual(
            read_job_results(self.path)[0]["attempts"],
            2,
        )

    def test_unconfirmed_recovery_rejected(self):
        claim_next_job(self.path)

        with self.assertRaises(RuntimeError):
            recover_interrupted_jobs(self.path)

    def test_invalid_completion_rejected(self):
        with self.assertRaises(RuntimeError):
            finish_job(self.path, "first", {})

    def test_completed_result_preserved(self):
        job = claim_next_job(self.path)

        finish_job(
            self.path,
            job["job_id"],
            {"passed": False, "score": 3},
        )

        result = read_job_results(self.path)[0]

        self.assertEqual(result["status"], "completed")
        self.assertFalse(result["result"]["passed"])
        self.assertEqual(result["result"]["score"], 3)


if __name__ == "__main__":
    unittest.main()
