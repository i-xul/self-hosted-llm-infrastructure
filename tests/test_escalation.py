import unittest

from workbench.escalation import build_escalation_package
from workbench.routed_loop import (
    manifest_sha256,
    sha256,
    source_hashes,
)


class EscalationTests(unittest.TestCase):

    def setUp(self):
        self.sources = {
            "policy.py": b"VALUE = 1\n",
            "health_report.py": b"import policy\n",
        }

        self.tests = b"# trusted fixture\n"

        hashes = source_hashes(self.sources)
        manifest = manifest_sha256(hashes)

        self.evaluation = {
            "candidate_manifest_sha256": manifest,
            "source_sha256": hashes,
            "acceptance_tests_sha256": sha256(self.tests),
            "passed": 1,
            "total_tests": 2,
            "accepted": False,
            "test_results": [
                {"test": "test_good", "status": "ok"},
                {"test": "test_bad", "status": "FAIL"},
            ],
            "output": "Example failure.",
        }

        self.summary = {
            "accepted": False,
            "escalation_required": True,
            "stop_reason": "models_exhausted",
            "best_model": "local-coder",
            "best_passed": 1,
            "best_attempt": 1,
            "acceptance_tests_sha256": sha256(self.tests),
            "attempts": [{
                "attempt": 1,
                "model": "local-coder",
                "evaluation": {
                    "candidate_manifest_sha256": manifest,
                    "candidate_executed": True,
                },
            }],
        }

    def build(self):
        return build_escalation_package(
            summary=self.summary,
            task="Repair the example.",
            sources=self.sources,
            evaluation=self.evaluation,
            acceptance_tests=self.tests,
            expected_tests=("test_good", "test_bad"),
        )

    def test_build_valid_package(self):
        package = self.build()

        self.assertEqual(package["best_passed"], 1)
        self.assertEqual(
            package["remaining_failed_tests"],
            ["test_bad"],
        )
        self.assertFalse(
            package["cloud_submission_authorized"]
        )
        self.assertIn("Example failure.", package["prompt"])

    def test_accepted_workflow_rejected(self):
        self.summary["accepted"] = True

        with self.assertRaises(ValueError):
            self.build()

    def test_modified_source_rejected(self):
        self.sources["policy.py"] = b"VALUE = 2\n"

        with self.assertRaises(ValueError):
            self.build()

    def test_review_paused_workflow_rejected(self):
        self.summary["stop_reason"] = "review_required"

        with self.assertRaises(ValueError):
            self.build()

    def test_unverified_candidate_rejected(self):
        self.summary["attempts"][0]["evaluation"][
            "candidate_executed"
        ] = False

        with self.assertRaises(ValueError):
            self.build()
