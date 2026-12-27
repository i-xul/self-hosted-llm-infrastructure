"""Tests for automatic local model routing."""

import unittest

from workbench.model_router import route_models


def outcome(status, passed=None, regressions=None):
    return {
        "status": status,
        "repaired_passed": passed,
        "accepted": (
            None if passed is None else status == "accepted"
        ),
        "regressed_tests": regressions or [],
    }


class ModelRouterTests(unittest.TestCase):

    def run_route(self, responses, baseline=9, limit=3):
        calls = []

        def evaluate(model):
            calls.append(model)
            return responses[model]

        result = route_models(
            models=list(responses),
            evaluate=evaluate,
            baseline_passed=baseline,
            total_tests=12,
            max_attempts=limit,
        )

        return result, calls

    def test_primary_success(self):
        result, calls = self.run_route({
            "coder": outcome("accepted", 12),
            "gemma": outcome("accepted", 12),
        })

        self.assertEqual(calls, ["coder"])
        self.assertTrue(result["accepted"])
        self.assertEqual(result["model_switches"], 0)

    def test_switch_after_failed_tests(self):
        result, calls = self.run_route({
            "coder": outcome("rejected", 11),
            "gemma": outcome("accepted", 12),
        })

        self.assertEqual(calls, ["coder", "gemma"])
        self.assertEqual(result["best_model"], "gemma")
        self.assertEqual(result["model_switches"], 1)

    def test_switch_after_invalid_candidate(self):
        result, calls = self.run_route({
            "phi4": outcome("invalid_candidate"),
            "gemma": outcome("accepted", 12),
        })

        self.assertTrue(result["accepted"])
        self.assertEqual(len(calls), 2)

    def test_preserve_best_result(self):
        result, _ = self.run_route({
            "coder": outcome("rejected", 11),
            "gemma": outcome("rejected", 10),
        })

        self.assertEqual(result["best_passed"], 11)
        self.assertEqual(result["best_model"], "coder")
        self.assertTrue(result["escalation_required"])

    def test_preserve_original_on_tie(self):
        result, _ = self.run_route({
            "coder": outcome("rejected", 11),
        }, baseline=11)

        self.assertIsNone(result["best_model"])
        self.assertEqual(result["best_passed"], 11)

    def test_reject_regressions(self):
        result, _ = self.run_route({
            "coder": outcome("rejected", 11, ["previously_passing"]),
        })

        self.assertEqual(result["best_passed"], 9)
        self.assertIsNone(result["best_model"])

    def test_stop_after_evaluation_error(self):
        result, calls = self.run_route({
            "coder": outcome("evaluation_error"),
            "gemma": outcome("accepted", 12),
        })

        self.assertEqual(len(calls), 1)
        self.assertEqual(result["stop_reason"], "evaluation_error")
        self.assertFalse(result["escalation_required"])

    def test_attempt_limit(self):
        result, calls = self.run_route({
            "coder": outcome("rejected", 10),
            "gemma": outcome("rejected", 11),
            "phi4": outcome("accepted", 12),
        }, limit=2)

        self.assertEqual(len(calls), 2)
        self.assertFalse(result["accepted"])
        self.assertEqual(result["stop_reason"], "attempt_limit")

    def test_already_accepted_baseline(self):
        result, calls = self.run_route({
            "coder": outcome("accepted", 12),
        }, baseline=12)

        self.assertTrue(result["accepted"])
        self.assertEqual(calls, [])

    def test_inconsistent_result_rejected(self):
        with self.assertRaises(ValueError):
            self.run_route({
                "coder": outcome("accepted", 11),
            })

    def test_duplicate_models_rejected(self):
        with self.assertRaises(ValueError):
            route_models(
                models=["coder", "coder"],
                evaluate=lambda model: outcome("accepted", 12),
                baseline_passed=9,
                total_tests=12,
            )
