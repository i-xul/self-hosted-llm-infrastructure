import hashlib
import unittest

from workbench.repository_router import route_repository_repair


class RepositoryRouterTests(unittest.TestCase):

    def setUp(self):
        self.candidate = b"VALUE = 1\n"

        self.previous = {
            "model": "original",
            "status": "unchanged_candidate_confirmed",
            "previous_results_reproduced": True,
            "model_switch_recommended": True,
            "discovery_complete": True,
            "accepted": False,
            "original_tests_passed": 227,
            "candidate_tests_expected": 2,
            "candidate_tests_discovered": 2,
            "candidate_tests_passed": 0,
            "candidate_test_results": {
                "test_a": "ERROR",
                "test_b": "ERROR",
            },
            "candidate_sha256": hashlib.sha256(
                self.candidate
            ).hexdigest(),
        }

        self.calls = []

    def generate(self, model):
        self.calls.append(model)

        return {
            "status": "review_required",
            "accepted": None,
            "repaired_passed": None,
            "regressed_tests": [],
            "candidate_executed": False,
        }

    def route(self, **kwargs):
        options = {
            "previous": self.previous,
            "candidate": self.candidate,
            "baseline_total": 227,
            "fallback_models": ["fallback"],
            "generate": self.generate,
        }

        options.update(kwargs)

        return route_repository_repair(**options)

    def test_cached_failure_triggers_model_switch(self):
        result = self.route()

        self.assertEqual(self.calls, ["fallback"])
        self.assertEqual(result["model_switches"], 1)
        self.assertTrue(
            result["attempts"][0]["evaluation"]["cached_evaluation"]
        )

    def test_review_gate_blocks_further_routing(self):
        result = self.route(
            fallback_models=["fallback", "another"]
        )

        self.assertEqual(self.calls, ["fallback"])
        self.assertEqual(result["stop_reason"], "review_required")
        self.assertFalse(result["accepted"])

    def test_modified_candidate_rejected(self):
        with self.assertRaises(ValueError):
            self.route(candidate=b"Different source")

        self.assertEqual(self.calls, [])

    def test_unconfirmed_failure_rejected(self):
        self.previous["previous_results_reproduced"] = False

        with self.assertRaises(ValueError):
            self.route()

    def test_automatic_unreviewed_acceptance_rejected(self):
        def unsafe_generate(model):
            return {
                "status": "accepted",
                "accepted": True,
                "repaired_passed": 2,
                "candidate_executed": True,
            }

        with self.assertRaises(ValueError):
            self.route(generate=unsafe_generate)


if __name__ == "__main__":
    unittest.main()
