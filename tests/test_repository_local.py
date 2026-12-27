import json
import tempfile
import unittest

from pathlib import Path

from workbench.repository_external import sha256
from workbench.repository_local import run_local_generation
from workbench.repository_cli import build_parser


class RepositoryLocalTests(unittest.TestCase):

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)

        self.root = Path(self.temporary.name)

        self.context = {
            "repository": "example",
            "revision": "revision",
            "task": "Create a unit test.",
            "files": [{
                "path": "src/example.py",
                "content": "VALUE = 1\n",
                "sha256": sha256(b"VALUE = 1\n"),
            }],
        }

        self.source = (
            "import unittest\n"
            "\n"
            "class TestExample(unittest.TestCase):\n"
            "    def test_value(self):\n"
            "        self.assertEqual(1, 1)\n"
        )

    def response(self, source, reason="stop"):
        return {
            "response": source,
            "done": True,
            "done_reason": reason,
            "eval_count": 40,
        }

    def run_generation(self, responses, models=("first",)):
        responses = iter(responses)

        return run_local_generation(
            context_bytes=json.dumps(self.context).encode(),
            candidate_path="tests/test_example.py",
            test_class="TestExample",
            expected_methods=["test_value"],
            models=models,
            model_digests={
                model: "fixture-digest"
                for model in models
            },
            output_dir=self.root / "output",
            generate=lambda model, prompt: next(responses),
        )

    def test_valid_local_candidate(self):
        result = self.run_generation([
            self.response(self.source),
        ])

        self.assertEqual(result["status"], "review_required")
        self.assertFalse(result["candidate_executed"])

        self.assertTrue(
            (self.root / "output" / "candidate.py").exists()
        )

    def test_invalid_candidate_switches_model(self):
        result = self.run_generation(
            [
                self.response("Invalid response"),
                self.response(self.source),
            ],
            models=("first", "second"),
        )

        self.assertEqual(result["selected_model"], "second")
        self.assertEqual(result["model_switches"], 1)

    def test_local_attempts_exhausted(self):
        result = self.run_generation([
            self.response("Invalid response"),
        ])

        self.assertEqual(
            result["status"],
            "local_attempts_exhausted",
        )

        self.assertFalse(
            (self.root / "output" / "candidate.py").exists()
        )

    def test_truncated_response_rejected(self):
        result = self.run_generation([
            self.response(self.source, reason="length"),
        ])

        self.assertEqual(
            result["status"],
            "local_attempts_exhausted",
        )

    def test_wrong_test_class_rejected(self):
        result = self.run_generation([
            self.response(
                self.source.replace("TestExample", "WrongClass")
            ),
        ])

        self.assertEqual(
            result["status"],
            "local_attempts_exhausted",
        )

    def test_modified_context_rejected(self):
        self.context["files"][0]["content"] = "VALUE = 2\n"

        with self.assertRaises(ValueError):
            self.run_generation([
                self.response(self.source),
            ])

    def test_local_cli_registered(self):
        args = build_parser().parse_args([
            "local",
            "--context", "context.json",
            "--context-sha256", "a" * 64,
            "--candidate-path", "tests/test_example.py",
            "--test-class", "TestExample",
            "--models-manifest", "models.json",
            "--output", "output",
            "--model", "first",
            "--model", "second",
            "--expected-method", "test_value",
        ])

        self.assertEqual(args.model, ["first", "second"])


if __name__ == "__main__":
    unittest.main()
