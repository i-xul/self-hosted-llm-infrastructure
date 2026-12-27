"""Tests for bounded adaptive generation."""

import hashlib
import json
import tempfile
import unittest

from pathlib import Path

from workbench.generation_budget import generate_with_budget
from workbench.repository_local import run_local_generation
from workbench.repository_cli import build_parser


def response(reason="stop", source="example"):
    return {
        "done": True,
        "done_reason": reason,
        "response": source,
        "eval_count": 100,
    }


class GenerationBudgetTests(unittest.TestCase):

    def run_budget(self, reasons):
        pending = iter(reasons)
        calls = []
        recorded = []

        def generate(model, prompt, **options):
            calls.append((model, prompt, options))
            return response(next(pending))

        final, history = generate_with_budget(
            "local-model",
            "test prompt",
            generate=generate,
            record_response=lambda index, raw: recorded.append(
                (index, raw)
            ),
        )

        return final, history, calls, recorded

    def test_completed_response_not_retried(self):
        final, history, calls, recorded = self.run_budget(
            ["stop"]
        )
        self.assertEqual(len(history), 1)
        self.assertEqual(len(calls), 1)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(final["done_reason"], "stop")

    def test_generation_limit_increases_budget(self):
        final, history, calls, recorded = self.run_budget(
            ["length", "stop"]
        )
        self.assertEqual(len(history), 2)
        self.assertEqual(len(recorded), 2)
        self.assertEqual(calls[0][:2], calls[1][:2])
        self.assertEqual(history[0]["num_predict"], 2048)
        self.assertEqual(history[1]["num_predict"], 4096)
        self.assertEqual(history[0]["num_ctx"], 8192)
        self.assertEqual(history[1]["num_ctx"], 12288)
        self.assertEqual(final["done_reason"], "stop")

    def test_retry_limit_is_bounded(self):
        final, history, calls, recorded = self.run_budget(
            ["length", "length"]
        )
        self.assertEqual(len(calls), 2)
        self.assertEqual(len(history), 2)
        self.assertEqual(final["done_reason"], "length")

    def test_other_finish_reason_not_retried(self):
        final, history, calls, recorded = self.run_budget(
            ["error"]
        )
        self.assertEqual(len(calls), 1)
        self.assertEqual(final["done_reason"], "error")

    def test_network_error_not_retried(self):
        calls = []

        def generate(model, prompt, **options):
            calls.append(model)
            raise TimeoutError("fixture timeout")

        with self.assertRaises(TimeoutError):
            generate_with_budget(
                "local-model",
                "test prompt",
                generate=generate,
            )

        self.assertEqual(len(calls), 1)

    def test_budget_retry_before_model_switch(self):
        data = b"VALUE = 1"
        context = {
            "repository": "example",
            "revision": "revision",
            "task": "Write one unittest.",
            "files": [{
                "path": "src/example.py",
                "content": data.decode(),
                "sha256": hashlib.sha256(data).hexdigest(),
            }],
        }

        source = (
            "import unittest\n"
            "class TestExample(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(1, 1)\n"
        )

        calls = []

        def generate(model, prompt, **options):
            calls.append((model, options["num_predict"]))

            if model == "first":
                return response("length")

            return response("stop", source)

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "output"

            result = run_local_generation(
                context_bytes=json.dumps(context).encode(),
                candidate_path="tests/test_example.py",
                test_class="TestExample",
                expected_methods=["test_value"],
                models=["first", "second"],
                model_digests={
                    "first": "fixture",
                    "second": "fixture",
                },
                output_dir=output,
                generate=generate,
                adaptive_budget=True,
            )

            self.assertEqual(calls, [
                ("first", 2048),
                ("first", 4096),
                ("second", 2048),
            ])

            self.assertEqual(
                result["status"], "review_required"
            )
            self.assertEqual(result["model_switches"], 1)
            self.assertEqual(result["selected_model"], "second")
            self.assertFalse(result["candidate_executed"])

            self.assertEqual(
                len(result["attempts"][0]["generation_budget_attempts"]),
                2,
            )

            self.assertTrue(
                (output / "attempt-1" /
                 "budget-1-response.json").is_file()
            )

            self.assertTrue(
                (output / "attempt-1" /
                 "budget-2-response.json").is_file()
            )

    def test_cli_option(self):
        command = [
            "local",
            "--context", "context.json",
            "--context-sha256", "a" * 64,
            "--candidate-path", "tests/test_example.py",
            "--test-class", "TestExample",
            "--models-manifest", "models.json",
            "--output", "output",
            "--model", "first",
            "--expected-method", "test_value",
        ]

        default = build_parser().parse_args(command)
        adaptive = build_parser().parse_args(
            command + ["--adaptive-budget"]
        )

        self.assertFalse(default.adaptive_budget)
        self.assertTrue(adaptive.adaptive_budget)


if __name__ == "__main__":
    unittest.main()
