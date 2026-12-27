import hashlib
import unittest

from workbench.repository_candidate import recover_python_candidate


class RepositoryCandidateTests(unittest.TestCase):

    SOURCE = (
        "import unittest\n"
        "\n"
        "class TestExample(unittest.TestCase):\n"
        "    def test_value(self):\n"
        "        self.assertEqual(1, 1)\n"
    )

    def recover(self, response, **kwargs):
        return recover_python_candidate(
            response,
            expected_methods=["test_value"],
            **kwargs,
        )

    def test_plain_source(self):
        result = self.recover(self.SOURCE)

        self.assertEqual(result["source"], self.SOURCE)
        self.assertEqual(result["recovery_mode"], "plain")

    def test_fenced_source_with_explanation(self):
        response = (
            "Here is the repaired module:\n\n"
            "```python\n"
            + self.SOURCE
            + "```\n\n"
            "The implementation is complete."
        )

        result = self.recover(response)

        self.assertEqual(result["source"], self.SOURCE)
        self.assertEqual(result["recovery_mode"], "fenced")

    def test_invalid_python_rejected(self):
        with self.assertRaises(ValueError):
            self.recover("def broken(")

    def test_missing_test_methods_rejected(self):
        with self.assertRaises(ValueError):
            self.recover("VALUE = 1\n")

    def test_ambiguous_modules_rejected(self):
        alternative = self.SOURCE.replace(
            "assertEqual(1, 1)",
            "assertEqual(2, 2)",
        )

        response = (
            "```python\n"
            + self.SOURCE
            + "```\n"
            + "```python\n"
            + alternative
            + "```\n"
        )

        with self.assertRaises(ValueError):
            self.recover(response)

    def test_unchanged_candidate_rejected(self):
        digest = hashlib.sha256(
            self.SOURCE.encode("utf-8")
        ).hexdigest()

        with self.assertRaises(ValueError):
            self.recover(
                self.SOURCE,
                previous_sha256=digest,
            )


if __name__ == "__main__":
    unittest.main()
