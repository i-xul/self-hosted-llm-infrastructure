import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock

from workbench.routed_loop import (
    manifest_sha256,
    run_routed_repair,
    sha256,
    source_hashes,
)


class RoutedLoopTests(unittest.TestCase):

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)

        self.output = Path(self.temp.name) / "run"

        self.original = {
            "policy.py": b"VALUE = 1\n",
            "health_report.py": b"import policy\n",
        }

        self.candidate = {
            "policy.py": b"VALUE = 2\n",
            "health_report.py": b"import policy\n",
        }

        self.tests = b"# trusted test fixture\n"
        self.names = ("test_example",)

        self.baseline = self.make_result(
            self.original, passed=0
        )

        self.approved = manifest_sha256(
            source_hashes(self.candidate)
        )

        self.response = {
            "done": True,
            "done_reason": "stop",
            "response": (
                "<<<FILE:policy.py>>>\n"
                "VALUE = 2\n"
                "<<<END FILE>>>\n"
                "<<<FILE:health_report.py>>>\n"
                "import policy\n"
                "<<<END FILE>>>\n"
            ),
        }

        self.runner = Mock()

        self.runner.run_reviewed_files.return_value = (
            self.make_result(self.candidate, passed=1)
        )

    def make_result(self, sources, passed):
        hashes = source_hashes(sources)

        return {
            "candidate_manifest_sha256": manifest_sha256(hashes),
            "source_sha256": hashes,
            "acceptance_tests_sha256": sha256(self.tests),
            "passed": passed,
            "total_tests": 1,
            "accepted": passed == 1,
            "test_results": [{
                "test": "test_example",
                "status": "ok" if passed else "FAIL",
            }],
            "output": "Example acceptance feedback.",
        }

    def run_repair(self, generate, approved=None):
        return run_routed_repair(
            task="Repair the example.",
            sources=self.original,
            baseline=self.baseline,
            acceptance_tests=self.tests,
            expected_tests=self.names,
            models=["coder", "gemma"],
            approved_manifests=(
                [self.approved] if approved is None else approved
            ),
            output_dir=self.output,
            generate=generate,
            runner=self.runner,
        )

    def test_primary_success(self):
        generate = Mock(return_value=self.response)

        result = self.run_repair(generate)

        self.assertTrue(result["accepted"])
        self.assertEqual(result["attempt_count"], 1)
        self.assertEqual(result["best_model"], "coder")
        generate.assert_called_once()
        self.runner.run_reviewed_files.assert_called_once()

    def test_automatic_switch_after_invalid_response(self):
        generate = Mock(side_effect=[
            {"done": False},
            self.response,
        ])

        result = self.run_repair(generate)

        self.assertTrue(result["accepted"])
        self.assertEqual(result["best_model"], "gemma")
        self.assertEqual(result["model_switches"], 1)
        self.assertEqual(generate.call_count, 2)
        self.runner.run_reviewed_files.assert_called_once()

    def test_review_gate_blocks_execution(self):
        generate = Mock(return_value=self.response)

        result = self.run_repair(generate, approved=[])

        self.assertFalse(result["accepted"])
        self.assertEqual(result["stop_reason"], "review_required")
        self.assertFalse(result["escalation_required"])
        self.assertEqual(result["attempt_count"], 1)
        self.runner.run_reviewed_files.assert_not_called()

        self.assertTrue(
            (self.output / "attempt-1" / "candidate-files"
             / "policy.py").is_file()
        )

    def test_docker_failure_stops_routing(self):
        self.runner.run_reviewed_files.side_effect = (
            RuntimeError("Docker unavailable")
        )

        generate = Mock(return_value=self.response)

        result = self.run_repair(generate)

        self.assertEqual(result["stop_reason"], "evaluation_error")
        self.assertFalse(result["escalation_required"])
        generate.assert_called_once()

    def test_failed_acceptance_triggers_switch(self):
        self.runner.run_reviewed_files.side_effect = [
            self.make_result(self.candidate, passed=0),
            self.make_result(self.candidate, passed=1),
        ]

        generate = Mock(return_value=self.response)

        result = self.run_repair(generate)

        self.assertTrue(result["accepted"])
        self.assertEqual(result["best_model"], "gemma")
        self.assertEqual(result["model_switches"], 1)
        self.assertEqual(generate.call_count, 2)

    def test_baseline_integrity_failure(self):
        self.baseline["source_sha256"] = {}

        generate = Mock(return_value=self.response)

        with self.assertRaises(ValueError):
            self.run_repair(generate)

        generate.assert_not_called()
        self.runner.run_reviewed_files.assert_not_called()


    def run_chain(self, baseline_statuses, candidate_statuses):
        names = tuple(
            f"test_case_{index}"
            for index in range(len(baseline_statuses))
        )

        def evaluation(sources, statuses, feedback):
            passed = statuses.count("ok")
            result = self.make_result(sources, passed)

            result.update({
                "passed": passed,
                "accepted": passed == len(names),
                "total_tests": len(names),
                "test_results": [
                    {"test": name, "status": status}
                    for name, status in zip(names, statuses)
                ],
                "output": feedback,
            })

            return result

        responses = []
        evaluations = []
        approved = []

        for index, statuses in enumerate(candidate_statuses, start=2):
            candidate = {
                "policy.py": (f"VALUE = {index}" + chr(10)).encode(),
                "health_report.py": b"import policy" + bytes([10]),
            }

            approved.append(
                manifest_sha256(source_hashes(candidate))
            )

            response = dict(self.response)
            response["response"] = response["response"].replace(
                "VALUE = 2", f"VALUE = {index}"
            )

            from workbench.bundle_parser import recover_bundle

            parsed, _ = recover_bundle(response["response"])
            self.assertEqual(parsed, candidate)

            responses.append(response)

            evaluations.append(
                evaluation(candidate, statuses, f"Feedback {index}")
            )

        generate = Mock(side_effect=responses)
        self.runner.run_reviewed_files.side_effect = evaluations

        result = run_routed_repair(
            task="Repair the example.",
            sources=self.original,
            baseline=evaluation(
                self.original,
                baseline_statuses,
                "Original feedback",
            ),
            acceptance_tests=self.tests,
            expected_tests=names,
            models=[
                f"model-{i}"
                for i in range(len(responses))
            ],
            approved_manifests=approved,
            output_dir=self.output,
            generate=generate,
            runner=self.runner,
            chain_repairs=True,
        )

        prompts = [
            call.args[1] for call in generate.call_args_list
        ]

        return result, prompts

    def test_chain_promotes_improved_candidate(self):
        result, prompts = self.run_chain(
            ["FAIL", "FAIL", "FAIL"],
            [
                ["ok", "FAIL", "FAIL"],
                ["ok", "ok", "FAIL"],
                ["ok", "ok", "ok"],
            ],
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["best_passed"], 3)
        self.assertEqual(result["model_switches"], 2)

        self.assertIn("VALUE = 1", prompts[0])
        self.assertIn("VALUE = 2", prompts[1])
        self.assertIn("Feedback 2", prompts[1])
        self.assertIn("VALUE = 3", prompts[2])
        self.assertIn("Feedback 3", prompts[2])

    def test_chain_rejects_regression(self):
        result, prompts = self.run_chain(
            ["ok", "FAIL", "FAIL"],
            [
                ["FAIL", "ok", "ok"],
                ["ok", "ok", "ok"],
            ],
        )

        self.assertTrue(result["accepted"])
        self.assertIn("VALUE = 1", prompts[1])

        first = result["attempts"][0]["evaluation"]

        self.assertEqual(first["regressed_tests"], ["test_case_0"])
        self.assertFalse(first["promoted_to_next_repair"])

    def test_chain_preserves_intermediate_candidate(self):
        result, prompts = self.run_chain(
            ["FAIL", "FAIL", "FAIL"],
            [
                ["ok", "FAIL", "FAIL"],
                ["FAIL", "ok", "ok"],
                ["ok", "ok", "FAIL"],
            ],
        )

        self.assertFalse(result["accepted"])
        self.assertEqual(result["best_passed"], 2)
        self.assertEqual(result["best_model"], "model-2")

        self.assertIn("VALUE = 2", prompts[1])
        self.assertIn("VALUE = 2", prompts[2])
        self.assertNotIn("VALUE = 3", prompts[2])

        second = result["attempts"][1]["evaluation"]

        self.assertFalse(second["promoted_to_next_repair"])
