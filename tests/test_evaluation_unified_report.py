"""Regression tests for unified benchmark reporting."""

import unittest

from workbench.evaluation_unified_report import (
    compare_evaluations,
    generation_speed,
    numeric_summary,
    valid_digest,
    validate_evaluation,
    validate_tokens,
)


def evaluation(statuses):
    return {
        "total_tests": len(statuses),
        "passed": statuses.count("ok"),
        "failed": statuses.count("FAIL"),
        "errors": statuses.count("ERROR"),
        "accepted": all(value == "ok" for value in statuses),
        "test_results": [
            {"test": f"test_{index}", "status": status}
            for index, status in enumerate(statuses)
        ],
    }


class UnifiedReportTests(unittest.TestCase):

    def test_generation_speed(self):
        self.assertEqual(
            generation_speed({
                "eval_count": 100,
                "eval_duration": 2_000_000_000,
            }),
            50.0,
        )

    def test_missing_generation_duration(self):
        self.assertIsNone(generation_speed({"eval_count": 10}))

    def test_zero_generation_duration(self):
        self.assertIsNone(
            generation_speed({
                "eval_count": 10,
                "eval_duration": 0,
            })
        )

    def test_numeric_summary(self):
        result = numeric_summary([1, 2, 3, None])
        self.assertEqual(result["mean"], 2)
        self.assertEqual(result["median"], 2)
        self.assertEqual(result["count"], 3)

    def test_empty_summary(self):
        self.assertIsNone(numeric_summary([])["mean"])

    def test_valid_digest(self):
        self.assertTrue(valid_digest("a" * 64))
        self.assertFalse(valid_digest("x" * 64))
        self.assertFalse(valid_digest(None))

    def test_exact_tokenizer(self):
        result = validate_tokens({
            "tokens": 100,
            "ollama_prompt_tokens": 100,
            "exact_match": True,
            "margin": 256,
            "input_bound": 356,
        }, 100)

        self.assertEqual(result["absolute_difference"], 0)

    def test_tokenizer_mismatch(self):
        with self.assertRaises(ValueError):
            validate_tokens({
                "tokens": 100,
                "ollama_prompt_tokens": 101,
                "exact_match": True,
                "margin": 256,
                "input_bound": 356,
            }, 101)

    def test_invalid_tokenizer_bound(self):
        with self.assertRaises(ValueError):
            validate_tokens({
                "tokens": 100,
                "ollama_prompt_tokens": 100,
                "exact_match": True,
                "margin": 256,
                "input_bound": 355,
            }, 100)

    def test_repair_improvement(self):
        result = compare_evaluations(
            evaluation(["ok", "FAIL", "ERROR"]),
            evaluation(["ok", "ok", "ok"]),
        )

        self.assertEqual(result["improvement"], 2)
        self.assertEqual(len(result["gained_tests"]), 2)
        self.assertTrue(result["accepted"])

    def test_repair_regression(self):
        result = compare_evaluations(
            evaluation(["ok", "ok", "FAIL"]),
            evaluation(["ok", "ERROR", "FAIL"]),
        )

        self.assertEqual(result["improvement"], -1)
        self.assertEqual(result["regressed_tests"], ["test_1"])

    def test_equal_score_with_changed_tests(self):
        result = compare_evaluations(
            evaluation(["ok", "FAIL"]),
            evaluation(["FAIL", "ok"]),
        )

        self.assertEqual(result["improvement"], 0)
        self.assertEqual(len(result["gained_tests"]), 1)
        self.assertEqual(len(result["regressed_tests"]), 1)

    def test_invalid_counts(self):
        item = evaluation(["ok", "FAIL"])
        item["passed"] = 2

        with self.assertRaises(ValueError):
            validate_evaluation(item)

    def test_duplicate_test_names(self):
        item = evaluation(["ok", "FAIL"])
        item["test_results"][1]["test"] = "test_0"

        with self.assertRaises(ValueError):
            validate_evaluation(item)

    def test_changed_test_selection(self):
        original = evaluation(["ok", "FAIL"])
        repaired = evaluation(["ok", "ok"])
        repaired["test_results"][1]["test"] = "other"

        with self.assertRaises(ValueError):
            compare_evaluations(original, repaired)

    def test_incorrect_acceptance(self):
        item = evaluation(["ok", "FAIL"])
        item["accepted"] = True

        with self.assertRaises(ValueError):
            validate_evaluation(item)


if __name__ == "__main__":
    unittest.main()
