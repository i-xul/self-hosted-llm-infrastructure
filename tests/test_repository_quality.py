import unittest

from workbench.repository_quality import evaluate_mutation_quality


class RepositoryQualityTests(unittest.TestCase):

    def record(
        self,
        mutation_id="M01",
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
            "mutation_id": mutation_id,
            "valid_experiment": valid,
            "classification": classification,
            "original_detected": original,
            "additional_detected": additional,
            "original_failure_count": int(original),
            "additional_failure_count": int(additional),
            "original_failed_tests": ["original"] if original else [],
            "additional_failed_tests": ["additional"] if additional else [],
        }

    def evaluate(self, records, expected=("M01",)):
        return evaluate_mutation_quality(
            records,
            expected_mutation_ids=expected,
            original_tests={"original"},
            additional_tests={"additional"},
        )

    def test_redundant_tests_have_no_demonstrated_value(self):
        result = self.evaluate([self.record()])

        self.assertEqual(
            result["status"],
            "no_demonstrated_incremental_value",
        )

        self.assertEqual(
            result["incremental_detection_count"], 0
        )

    def test_incremental_detection(self):
        result = self.evaluate([
            self.record(original=False),
        ])

        self.assertEqual(
            result["status"],
            "incremental_value_detected",
        )

        self.assertEqual(
            result["incremental_mutations"], ["M01"]
        )

        self.assertEqual(result["original_mutation_score"], 0)
        self.assertEqual(result["combined_mutation_score"], 100)

    def test_surviving_mutation(self):
        result = self.evaluate([
            self.record(original=False, additional=False),
        ])

        self.assertEqual(
            result["surviving_mutations"], ["M01"]
        )

        self.assertEqual(result["combined_mutation_score"], 0)

    def test_invalid_experiment_is_inconclusive(self):
        result = self.evaluate([
            self.record(valid=False),
        ])

        self.assertEqual(result["status"], "inconclusive")
        self.assertIsNone(result["combined_mutation_score"])
        self.assertFalse(result["evidence_complete"])

    def test_missing_experiment_is_inconclusive(self):
        result = self.evaluate(
            [self.record()],
            expected=("M01", "M02"),
        )

        self.assertEqual(result["status"], "inconclusive")
        self.assertEqual(result["missing_mutations"], ["M02"])

    def test_duplicate_mutation_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate([
                self.record(),
                self.record(),
            ])

    def test_inconsistent_classification_rejected(self):
        row = self.record()
        row["classification"] = "additional_only"

        with self.assertRaises(ValueError):
            self.evaluate([row])

    def test_unknown_test_identity_rejected(self):
        row = self.record()
        row["additional_failed_tests"] = ["unknown"]

        with self.assertRaises(ValueError):
            self.evaluate([row])

    def test_unexpected_mutation_rejected(self):
        with self.assertRaises(ValueError):
            self.evaluate([self.record(mutation_id="M99")])

    def test_quality_gate_never_authorizes_merge(self):
        result = self.evaluate([
            self.record(original=False),
        ])

        self.assertFalse(result["automatic_merge_authorized"])
        self.assertTrue(result["manual_quality_review_required"])


if __name__ == "__main__":
    unittest.main()
