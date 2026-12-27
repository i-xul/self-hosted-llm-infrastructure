import json
import unittest

from workbench.repository_external import sha256

from workbench.repository_workflow import (
    evaluate_repository_workflow,
    test_groups_sha256,
)


class RepositoryWorkflowTests(unittest.TestCase):

    def setUp(self):
        self.original = {"original"}
        self.additional = {"additional"}
        self.expected = {"M01"}

        self.acceptance = {
            "repository": "example",
            "revision": "test-revision",
            "candidate_sha256": "a" * 64,
            "accepted": True,
            "status": "functional_acceptance_passed",
            "manual_approval_verified": True,
            "snapshot_integrity_verified": True,
            "source_checkout_unchanged": True,
            "worktree_unchanged": True,
            "exact_success_identities": True,
            "automatic_merge_authorized": False,
            "original_tests_passed": 1,
            "additional_tests_passed": 1,
            "total_tests_passed": 2,
        }

        self.records = [self.record()]

    def record(
        self,
        original=True,
        additional=True,
        valid=True,
    ):
        if original and additional:
            classification = "both_detected"
        elif original:
            classification = "original_only"
        elif additional:
            classification = "additional_only"
        else:
            classification = "survived"

        return {
            "mutation_id": "M01",
            "valid_experiment": valid,
            "classification": classification,
            "original_detected": original,
            "additional_detected": additional,
            "original_failure_count": int(original),
            "additional_failure_count": int(additional),
            "original_failed_tests": ["original"] if original else [],
            "additional_failed_tests": ["additional"] if additional else [],
        }

    def inputs(self):
        records = json.dumps(self.records).encode("utf-8")

        evidence = {
            "repository": self.acceptance["repository"],
            "revision": self.acceptance["revision"],
            "candidate_sha256": self.acceptance["candidate_sha256"],
            "expected_mutation_ids": sorted(self.expected),
            "records_sha256": sha256(records),
            "test_groups_sha256": test_groups_sha256(
                self.original,
                self.additional,
            ),
        }

        return {
            "acceptance": self.acceptance,
            "original_tests": self.original,
            "additional_tests": self.additional,
            "expected_mutation_ids": self.expected,
            "evidence_manifest": evidence,
            "mutation_records": records,
        }

    def evaluate(self, **overrides):
        inputs = self.inputs()
        inputs.update(overrides)

        return evaluate_repository_workflow(**inputs)

    def test_functional_failure_stops_quality_review(self):
        self.acceptance["accepted"] = False

        result = self.evaluate()

        self.assertEqual(
            result["status"],
            "functional_acceptance_failed",
        )

        self.assertIsNone(result["quality_gate"])

    def test_missing_quality_evidence(self):
        result = self.evaluate(
            evidence_manifest=None,
            mutation_records=None,
        )

        self.assertEqual(
            result["status"],
            "awaiting_quality_evidence",
        )

    def test_incomplete_mutation_evidence(self):
        self.records = []

        result = self.evaluate()

        self.assertEqual(
            result["status"],
            "awaiting_quality_evidence",
        )

        self.assertFalse(result["quality_evidence_complete"])

    def test_no_incremental_value_retains_benchmark(self):
        result = self.evaluate()

        self.assertEqual(
            result["status"],
            "retain_as_benchmark",
        )

        self.assertEqual(
            result["recommended_action"],
            "retain_without_merging",
        )

    def test_incremental_value_requires_manual_review(self):
        self.records = [
            self.record(original=False),
        ]

        result = self.evaluate()

        self.assertEqual(
            result["status"],
            "manual_quality_review_required",
        )

        self.assertEqual(
            result["quality_gate"]["incremental_detection_count"],
            1,
        )

    def test_wrong_candidate_evidence_rejected(self):
        inputs = self.inputs()

        inputs["evidence_manifest"]["candidate_sha256"] = "b" * 64

        with self.assertRaises(ValueError):
            evaluate_repository_workflow(**inputs)

    def test_wrong_revision_evidence_rejected(self):
        inputs = self.inputs()

        inputs["evidence_manifest"]["revision"] = "wrong-revision"

        with self.assertRaises(ValueError):
            evaluate_repository_workflow(**inputs)

    def test_changed_mutation_records_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate(mutation_records=b"[]")

    def test_changed_test_groups_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate(additional_tests={"different_test"})

    def test_automatic_merge_never_authorized(self):
        result = self.evaluate()

        self.assertFalse(result["automatic_merge_authorized"])
        self.assertFalse(result["production_deployment_authorized"])
        self.assertTrue(result["manual_quality_review_required"])
        self.assertEqual(result["automated_cloud_requests"], 0)


if __name__ == "__main__":
    unittest.main()
