"""Regression tests for AST-based repair rejection."""

import hashlib
import json
import tempfile
import unittest

from pathlib import Path

from workbench.repository_candidate import python_ast_equivalent
from workbench.repository_local import run_local_generation


SOURCE = (
    "import unittest\n"
    "class TestExample(unittest.TestCase):\n"
    "    def test_value(self):\n"
    "        self.assertEqual(1, 1)\n"
)


def sha256(data):
    return hashlib.sha256(data).hexdigest()


class RepositoryASTGuardTests(unittest.TestCase):

    def test_comment_only_change_is_equivalent(self):
        changed = SOURCE.replace(
            "self.assertEqual(1, 1)",
            "self.assertEqual(1, 1)  # Comment",
        )

        self.assertTrue(
            python_ast_equivalent(SOURCE, changed)
        )

    def test_formatting_only_change_is_equivalent(self):
        changed = SOURCE.replace(
            "self.assertEqual(1, 1)",
            "self.assertEqual(1,1)",
        )

        self.assertTrue(
            python_ast_equivalent(SOURCE, changed)
        )

    def test_changed_assertion_is_not_equivalent(self):
        changed = SOURCE.replace(
            "self.assertEqual(1, 1)",
            "self.assertEqual(2, 1)",
        )

        self.assertFalse(
            python_ast_equivalent(SOURCE, changed)
        )

    def test_string_value_change_is_not_equivalent(self):
        before = 'VALUE = "old"'
        after = 'VALUE = "new"'

        self.assertFalse(
            python_ast_equivalent(before, after)
        )

    def test_type_comment_change_is_not_equivalent(self):
        before = "value = []  # type: list[int]"
        after = "value = []  # type: list[str]"

        self.assertFalse(
            python_ast_equivalent(before, after)
        )

    def run_generation(self, responses, models, repair=True):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)

        source = SOURCE.encode("utf-8")

        context = {
            "repository": "example",
            "revision": "revision",
            "task": "Write one unittest.",
            "files": [{
                "path": "src/example.py",
                "content": "VALUE = 1",
                "sha256": sha256(b"VALUE = 1"),
            }],
        }

        previous = {
            "source": source,
            "sha256": sha256(source),
            "feedback": "Correct the previous test.",
        } if repair else None

        pending = iter(responses)

        def generate(model, prompt):
            return {
                "done": True,
                "done_reason": "stop",
                "response": next(pending),
                "eval_count": 40,
            }

        output = Path(temporary.name) / "output"

        result = run_local_generation(
            context_bytes=json.dumps(context).encode("utf-8"),
            candidate_path="tests/test_example.py",
            test_class="TestExample",
            expected_methods=["test_value"],
            models=models,
            model_digests={
                model: "fixture-digest"
                for model in models
            },
            output_dir=output,
            previous=previous,
            generate=generate,
        )

        return result, output

    def test_comment_only_repair_is_rejected(self):
        changed = SOURCE + "# New comment\n"

        result, output = self.run_generation(
            [changed],
            ["first"],
        )

        self.assertEqual(
            result["status"],
            "local_attempts_exhausted",
        )

        self.assertEqual(
            result["attempts"][0]["error"],
            "Recovered candidate AST is unchanged.",
        )

        self.assertFalse(
            result["attempts"][0]["ast_changed"]
        )

        self.assertFalse(
            (output / "candidate.py").exists()
        )

    def test_ast_rejection_triggers_model_switch(self):
        unchanged = SOURCE + "# New comment\n"

        changed = SOURCE.replace(
            "self.assertEqual(1, 1)",
            "self.assertEqual(2, 1)",
        )

        result, output = self.run_generation(
            [unchanged, changed],
            ["first", "second"],
        )

        self.assertEqual(result["status"], "review_required")
        self.assertEqual(result["selected_model"], "second")
        self.assertEqual(result["model_switches"], 1)

        self.assertFalse(
            result["attempts"][0]["ast_changed"]
        )

        self.assertTrue(
            result["attempts"][1]["ast_changed"]
        )

        self.assertTrue(
            (output / "candidate.py").is_file()
        )

        self.assertFalse(result["candidate_executed"])

    def test_initial_generation_remains_supported(self):
        result, output = self.run_generation(
            [SOURCE],
            ["first"],
            repair=False,
        )

        self.assertEqual(result["status"], "review_required")
        self.assertTrue(
            (output / "candidate.py").is_file()
        )

        self.assertFalse(result["candidate_executed"])


if __name__ == "__main__":
    unittest.main()
