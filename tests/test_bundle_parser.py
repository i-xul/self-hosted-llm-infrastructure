"""Regression tests for bounded multi-file format recovery."""

import unittest

from workbench.bundle_parser import parse_bundle, recover_bundle


VALID = (
    "<<<FILE:policy.py>>>\n"
    "def parse_policy(text):\n"
    "    return []\n"
    "<<<END FILE>>>\n"
    "<<<FILE:health_report.py>>>\n"
    "import policy\n"
    "<<<END FILE>>>"
)


class BundleParserTests(unittest.TestCase):

    def test_strict_valid(self):
        sources, mode = recover_bundle(VALID)

        self.assertEqual(mode, "strict")
        self.assertEqual(sources, parse_bundle(VALID))

    def test_outer_markdown_fence(self):
        sources, mode = recover_bundle(
            "```python\n" + VALID + "\n```"
        )

        self.assertEqual(mode, "outer_markdown_fence")
        self.assertEqual(sources, parse_bundle(VALID))

    def test_trailing_note(self):
        sources, mode = recover_bundle(
            VALID + "\n\nNote: Corrected both files."
        )

        self.assertEqual(mode, "trailing_note")
        self.assertEqual(sources, parse_bundle(VALID))

    def test_note_that(self):
        sources, mode = recover_bundle(
            VALID + "\nNote that both files were corrected."
        )

        self.assertEqual(mode, "trailing_note")
        self.assertEqual(sources, parse_bundle(VALID))

    def test_combined_wrappers(self):
        sources, mode = recover_bundle(
            "```python\n" + VALID
            + "\n```\nNote: Corrected both files."
        )

        self.assertEqual(
            mode,
            "outer_markdown_fence+trailing_note",
        )

        self.assertEqual(sources, parse_bundle(VALID))

    def test_reject_unsafe_or_incomplete_formats(self):
        invalid = (
            VALID + "\n" + VALID,
            VALID.replace("policy.py", "../escape.py"),
            VALID.replace("policy.py", "unknown.py"),
            VALID.replace("return []", "return ["),
            VALID.replace("<<<END FILE>>>", "", 1),
            VALID.split("<<<FILE:health_report.py>>>")[0],
            "Unexpected introduction\n" + VALID,
            "```python\n" + VALID,
            VALID + "\nprint('extra code')",
            VALID + "\nNote: text\nprint('extra code')",
            VALID + "\nNote: <<<FILE:extra.py>>>",
        )

        for text in invalid:
            with self.subTest(text=text):
                with self.assertRaises((ValueError, SyntaxError)):
                    recover_bundle(text)


if __name__ == "__main__":
    unittest.main()
