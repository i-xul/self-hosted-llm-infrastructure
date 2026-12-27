import unittest

from unittest.mock import patch

from workbench.repository_external import sha256
from workbench.repository_test_runner import DOCKER_IMAGE

from workbench.repository_acceptance import (
    validate_approval,
    validate_candidate_path,
    evaluate_acceptance,
    run_reviewed_candidate,
)


class RepositoryAcceptanceTests(unittest.TestCase):

    def setUp(self):
        self.source = b"def test_example():\n    pass\n"
        self.digest = sha256(self.source)

        self.receipt = {
            "source": self.source,
            "metadata": {
                "status": "review_required",
                "candidate_sha256": self.digest,
                "candidate_executed": False,
                "manual_approval_required": True,
                "automatic_merge_authorized": False,
                "protected_source_unchanged": True,
            },
        }

        self.original = "test_original (suite.Original.test_original)"
        self.additional = "test_added (suite.Additional.test_added)"

        self.result = {
            "docker_image": DOCKER_IMAGE,
            "exit_code": 0,
            "passed": True,
            "test_count": 2,
            "stdout": "",
            "stderr": (
                f"{self.original} ... ok\n"
                f"{self.additional} ... ok\n"
                "Ran 2 tests in 0.001s\n"
                "OK\n"
            ),
        }

    def evaluate(self, result=None):
        return evaluate_acceptance(
            self.result if result is None else result,
            original_tests={self.original},
            additional_tests={self.additional},
        )

    def test_explicit_approval(self):
        self.assertEqual(
            validate_approval(self.receipt, self.digest),
            self.source,
        )

    def test_missing_approval_rejected(self):
        with self.assertRaises(ValueError):
            validate_approval(self.receipt, None)

    def test_wrong_approval_hash_rejected(self):
        with self.assertRaises(ValueError):
            validate_approval(self.receipt, "0" * 64)

    def test_changed_candidate_rejected(self):
        self.receipt["source"] = b"Changed source"

        with self.assertRaises(ValueError):
            validate_approval(self.receipt, self.digest)

    def test_invalid_review_status_rejected(self):
        self.receipt["metadata"]["status"] = "accepted"

        with self.assertRaises(ValueError):
            validate_approval(self.receipt, self.digest)

    def test_unsafe_candidate_paths_rejected(self):
        for path in (
            "../test_example.py",
            "src/decoder.py",
            "tests/../test_example.py",
            "tests/nested/test_example.py",
            "C:/tests/test_example.py",
        ):
            with self.subTest(path=path):
                with self.assertRaises(ValueError):
                    validate_candidate_path(path)

    def test_successful_acceptance(self):
        result = self.evaluate()

        self.assertTrue(result["accepted"])
        self.assertEqual(result["total_tests_passed"], 2)

    def test_failed_additional_test(self):
        result = dict(self.result)

        result["stderr"] = result["stderr"].replace(
            f"{self.additional} ... ok",
            f"{self.additional} ... FAIL",
        )

        result["exit_code"] = 1
        result["passed"] = False

        summary = self.evaluate(result)

        self.assertFalse(summary["accepted"])
        self.assertEqual(summary["original_tests_passed"], 1)
        self.assertEqual(summary["additional_tests_passed"], 0)

    def test_wrong_docker_image_rejected(self):
        result = dict(self.result)
        result["docker_image"] = "unexpected-image"

        self.assertFalse(self.evaluate(result)["accepted"])

    def test_incomplete_discovery_rejected(self):
        result = dict(self.result)
        result["test_count"] = 1

        self.assertFalse(self.evaluate(result)["accepted"])

    def test_missing_approval_blocks_docker(self):
        with patch(
            "workbench.repository_acceptance.run_repository_tests"
        ) as runner:
            with self.assertRaises(ValueError):
                run_reviewed_candidate(
                    receipt=self.receipt,
                    approved_sha256=None,
                    candidate_path="tests/test_example.py",
                    source_repository="unused",
                    worktree="unused",
                    baseline_manifest={},
                    baseline_result={},
                    expected_additional_tests=set(),
                    output_dir="unused",
                )

            runner.assert_not_called()

    def test_acceptance_preserves_quality_gate(self):
        result = self.evaluate()

        self.assertTrue(result["accepted"])
        self.assertTrue(result["quality_review_required"])
        self.assertFalse(result["automatic_merge_authorized"])


if __name__ == "__main__":
    unittest.main()
