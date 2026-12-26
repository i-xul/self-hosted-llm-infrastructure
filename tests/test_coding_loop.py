import hashlib
import tempfile
import unittest

from pathlib import Path
from unittest.mock import Mock

from workbench.coding_loop import run_loop


SOURCE_A = "def example(): return False\n"
SOURCE_B = "def example(): return True\n"


def response(source):
    return {
        "response": source,
        "done": True,
        "done_reason": "stop",
        "eval_count": 10,
    }


def digest(source):
    return hashlib.sha256(
        source.encode("utf-8")
    ).hexdigest()


def evaluation(accepted):
    return {
        "passed": 6 if accepted else 5,
        "failed": 0 if accepted else 1,
        "errors": 0,
        "accepted": accepted,
        "output": "Example acceptance test feedback.",
    }


class CodingLoopTests(unittest.TestCase):

    def run_example(self, generate, evaluate, approved, limit=2):
        with tempfile.TemporaryDirectory() as directory:
            return run_loop(
                task="Correct the implementation.",
                starter=SOURCE_A,
                generate=generate,
                evaluate=evaluate,
                approved_hashes=approved,
                output_dir=Path(directory) / "run",
                max_attempts=limit,
            )

    def test_first_attempt_accepted(self):
        generate = Mock(return_value=response(SOURCE_B))
        evaluate = Mock(return_value=evaluation(True))

        result = self.run_example(
            generate,
            evaluate,
            {digest(SOURCE_B)},
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["attempts"], 1)

    def test_successful_self_repair(self):
        generate = Mock(side_effect=[
            response(SOURCE_A),
            response(SOURCE_B),
        ])

        evaluate = Mock(side_effect=[
            evaluation(False),
            evaluation(True),
        ])

        result = self.run_example(
            generate,
            evaluate,
            {digest(SOURCE_A), digest(SOURCE_B)},
        )

        self.assertTrue(result["accepted"])
        self.assertEqual(result["attempts"], 2)

        second_prompt = generate.call_args_list[1].args[0]

        self.assertIn(
            "Example acceptance test feedback.",
            second_prompt,
        )

    def test_unknown_candidate_requires_review(self):
        generate = Mock(return_value=response(SOURCE_B))
        evaluate = Mock()

        result = self.run_example(
            generate,
            evaluate,
            {digest(SOURCE_A)},
        )

        self.assertEqual(result["status"], "review_required")
        evaluate.assert_not_called()

    def test_attempt_limit(self):
        generate = Mock(return_value=response(SOURCE_A))
        evaluate = Mock(return_value=evaluation(False))

        result = self.run_example(
            generate,
            evaluate,
            {digest(SOURCE_A)},
            limit=1,
        )

        self.assertEqual(
            result["status"],
            "attempt_limit_reached",
        )

    def test_repeated_candidate_stops(self):
        generate = Mock(return_value=response(SOURCE_A))
        evaluate = Mock(return_value=evaluation(False))

        result = self.run_example(
            generate,
            evaluate,
            {digest(SOURCE_A)},
        )

        self.assertEqual(result["status"], "repeated_candidate")
        evaluate.assert_called_once()

    def test_invalid_candidate_rejected(self):
        generate = Mock(
            return_value=response("def invalid(")
        )

        evaluate = Mock()

        result = self.run_example(
            generate,
            evaluate,
            set(),
        )

        self.assertEqual(result["status"], "invalid_candidate")
        evaluate.assert_not_called()


if __name__ == "__main__":
    unittest.main()
