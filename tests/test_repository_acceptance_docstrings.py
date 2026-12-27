import unittest

from workbench.repository_acceptance import (
    successful_test_names,
)


class RepositoryAcceptanceDocstringTests(unittest.TestCase):

    first = "test_first (suite.Example.test_first)"
    second = "test_second (suite.Example.test_second)"

    def parse(self, lines):
        return successful_test_names({
            "stdout": "",
            "stderr": chr(10).join(lines),
        })

    def test_single_line_success(self):
        self.assertEqual(
            self.parse([self.first + " ... ok"]),
            {self.first},
        )

    def test_docstring_success(self):
        self.assertEqual(
            self.parse([
                self.first,
                "Description of test. ... ok",
            ]),
            {self.first},
        )

    def test_mixed_success_formats(self):
        self.assertEqual(
            self.parse([
                self.first,
                "Description of test. ... ok",
                self.second + " ... ok",
            ]),
            {self.first, self.second},
        )

    def test_docstring_failure_not_counted(self):
        self.assertEqual(
            self.parse([
                self.first,
                "Description of test. ... FAIL",
                self.second + " ... ok",
            ]),
            {self.second},
        )

    def test_docstring_error_not_counted(self):
        self.assertEqual(
            self.parse([
                self.first,
                "Description of test. ... ERROR",
            ]),
            set(),
        )

    def test_docstring_skip_not_counted(self):
        self.assertEqual(
            self.parse([
                self.first,
                "Description of test. ... skipped",
            ]),
            set(),
        )

    def test_incomplete_result_not_counted(self):
        self.assertEqual(
            self.parse([
                self.first,
                self.second + " ... ok",
            ]),
            {self.second},
        )

    def test_duplicate_identity_rejected(self):
        with self.assertRaises(ValueError):
            self.parse([
                self.first + " ... ok",
                self.first,
                "Description of test. ... ok",
            ])
