"""Evaluation report regression tests."""

import json
import sqlite3
import tempfile
import unittest

from pathlib import Path

from workbench.evaluation_checkpoint import (
    initialize_checkpoint,
    claim_next_job,
    finish_job,
)

from workbench.evaluation_report import (
    build_report,
    render_markdown,
    write_reports,
)


class EvaluationReportTests(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.root = Path(directory.name)
        self.checkpoint = self.root / "checkpoint.sqlite3"

        self.plan = {
            "model": "test-model",
            "profile": "quick",
            "jobs": [
                {
                    "job_id": f"job-{index}",
                    "kind": "prompt",
                    "thinking": False,
                }
                for index in range(1, 4)
            ],
        }

        initialize_checkpoint(
            self.checkpoint,
            self.plan,
        )

    def complete_job(self, tokens=100, seconds=2, complete=True):
        job = claim_next_job(self.checkpoint)

        finish_job(
            self.checkpoint,
            job["job_id"],
            {
                "answer_complete": complete,
                "quality_status": "manual_review_required",
                "client_duration_seconds": 5,
                "response": {
                    "response": "Test answer",
                    "eval_count": tokens,
                    "eval_duration": int(seconds * 1000000000),
                    "done_reason": (
                        "stop" if complete else "length"
                    ),
                },
            },
        )

    def test_partial_checkpoint(self):
        self.complete_job()

        report = build_report(self.checkpoint)

        self.assertEqual(report["progress"]["completed"], 1)
        self.assertEqual(report["progress"]["pending"], 2)
        self.assertEqual(report["performance"]["total_generated_tokens"], 100)

    def test_empty_checkpoint(self):
        report = build_report(self.checkpoint)

        self.assertEqual(report["progress"]["completed"], 0)

        self.assertIsNone(
            report["performance"]["weighted_generation_speed"]
        )

    def test_weighted_generation_speed(self):
        self.complete_job(tokens=100, seconds=2)
        self.complete_job(tokens=300, seconds=10)

        report = build_report(self.checkpoint)

        self.assertAlmostEqual(
            report["performance"]["weighted_generation_speed"],
            400 / 12,
        )

        self.assertEqual(
            report["performance"]["mean_generation_speed"],
            40,
        )

    def test_incomplete_answer_is_not_correctness(self):
        self.complete_job(complete=False)

        report = build_report(self.checkpoint)

        self.assertEqual(report["answers"]["incomplete"], 1)
        self.assertEqual(report["answers"]["complete"], 0)

        self.assertEqual(
            report["quality"]["manual_review_required"], 1
        )

    def test_failed_job(self):
        job = claim_next_job(self.checkpoint)

        finish_job(
            self.checkpoint,
            job["job_id"],
            {"error": "Simulation"},
            status="failed",
        )

        report = build_report(self.checkpoint)

        self.assertEqual(report["progress"]["failed"], 1)
        self.assertEqual(report["jobs"][0]["error"], "Simulation")

    def test_report_files_and_read_only_checkpoint(self):
        self.complete_job()

        before = self.checkpoint.read_bytes()

        output = self.root / "reports"

        report = write_reports(
            self.checkpoint,
            output,
            dataset_kind="simulation",
        )

        self.assertEqual(
            self.checkpoint.read_bytes(),
            before,
        )

        saved = json.loads(
            (output / "report.json").read_text(
                encoding="utf-8"
            )
        )

        self.assertEqual(saved, report)

        markdown = (output / "report.md").read_text(
            encoding="utf-8"
        )

        self.assertIn("## Individual Jobs", markdown)
        self.assertIn("simulation", markdown)

    def test_corrupted_plan_rejected(self):
        database = sqlite3.connect(self.checkpoint)

        try:
            database.execute(
                "UPDATE metadata SET plan_sha256 = 'invalid'"
            )
            database.commit()
        finally:
            database.close()

        with self.assertRaises(RuntimeError):
            build_report(self.checkpoint)

    def test_existing_reports_not_overwritten(self):
        output = self.root / "reports"

        write_reports(self.checkpoint, output)

        with self.assertRaises(FileExistsError):
            write_reports(self.checkpoint, output)


if __name__ == "__main__":
    unittest.main()
