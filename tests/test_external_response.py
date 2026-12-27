import unittest
from unittest.mock import Mock

from workbench.external_response import (
    prepare_response,
    evaluate_response,
)

from workbench.routed_loop import (
    manifest_sha256,
    sha256,
    source_hashes,
)


class ExternalResponseTests(unittest.TestCase):

    def setUp(self):
        original = {
            "policy.py": b"VALUE = 1\n",
            "health_report.py": b"import policy\n",
        }

        hashes = source_hashes(original)

        self.tests = b"# trusted fixture\n"

        self.package = {
            "status": "awaiting_manual_escalation",
            "sources": {
                name: content.decode("utf-8")
                for name, content in original.items()
            },
            "source_sha256": hashes,
            "candidate_manifest_sha256": manifest_sha256(hashes),
            "prompt": "Repair the example.",
            "prompt_sha256": sha256(b"Repair the example."),
            "acceptance_tests_sha256": sha256(self.tests),
            "best_passed": 1,
            "total_tests": 2,
            "passing_tests": ["test_good"],
            "remaining_failed_tests": ["test_bad"],
        }

        self.response = (
            "<<<FILE:policy.py>>>\n"
            "VALUE = 2\n"
            "<<<END FILE>>>\n"
            "<<<FILE:health_report.py>>>\n"
            "import policy\n"
            "<<<END FILE>>>"
        )

        _, self.review = prepare_response(
            self.package, self.response, self.tests
        )

        self.runner = Mock()

        self.runner.run_reviewed_files.return_value = {
            "candidate_manifest_sha256":
                self.review["candidate_manifest_sha256"],
            "source_sha256": self.review["source_sha256"],
            "acceptance_tests_sha256": sha256(self.tests),
            "passed": 2,
            "total_tests": 2,
            "accepted": True,
            "test_results": [
                {"test": "test_good", "status": "ok"},
                {"test": "test_bad", "status": "ok"},
            ],
        }

    def evaluate(self, approved):
        return evaluate_response(
            package=self.package,
            response_text=self.response,
            acceptance_tests=self.tests,
            approved_manifest=approved,
            runner=self.runner,
        )

    def test_prepare_valid_response(self):
        self.assertEqual(self.review["status"], "review_required")
        self.assertFalse(self.review["candidate_executed"])
        self.assertTrue(self.review["candidate_changed"])

    def test_invalid_response_rejected(self):
        with self.assertRaises((ValueError, SyntaxError)):
            prepare_response(self.package, "Invalid response", self.tests)

    def test_unapproved_execution_blocked(self):
        with self.assertRaises(ValueError):
            self.evaluate(None)

        self.runner.run_reviewed_files.assert_not_called()

    def test_modified_tests_rejected(self):
        with self.assertRaises(ValueError):
            prepare_response(
                self.package, self.response, b"Modified tests"
            )

    def test_approved_response_accepted(self):
        result = self.evaluate(
            self.review["candidate_manifest_sha256"]
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["score_change"], 1)

    def test_regression_detected(self):
        result = self.runner.run_reviewed_files.return_value

        result["accepted"] = False
        result["passed"] = 1
        result["test_results"][0]["status"] = "FAIL"

        outcome = self.evaluate(
            self.review["candidate_manifest_sha256"]
        )

        self.assertFalse(outcome["accepted"])
        self.assertEqual(outcome["regressed_tests"], ["test_good"])
