import sys
import unittest
from pathlib import Path

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "benchmarks"),
)

from lib.chatml import build_qwen3_chatml_prompt


class Qwen3ChatMLTests(unittest.TestCase):

    def test_thinking_disabled(self):
        expected = (
            "<|im_start|>user\n"
            "Hello<|im_end|>\n"
            "<|im_start|>assistant\n"
            "<think>\n\n</think>\n\n"
        )

        self.assertEqual(
            build_qwen3_chatml_prompt(
                "Hello",
                think_enabled=False,
            ),
            expected,
        )

    def test_thinking_enabled(self):
        expected = (
            "<|im_start|>user\n"
            "Hello<|im_end|>\n"
            "<|im_start|>assistant\n"
        )

        self.assertEqual(
            build_qwen3_chatml_prompt(
                "Hello",
                think_enabled=True,
            ),
            expected,
        )

    def test_default_thinking_disabled(self):
        self.assertEqual(
            build_qwen3_chatml_prompt("Hello"),
            build_qwen3_chatml_prompt(
                "Hello",
                think_enabled=False,
            ),
        )

    def test_unicode_preserved(self):
        prompt = "Hyv\u00e4\u00e4 p\u00e4iv\u00e4\u00e4!"
        result = build_qwen3_chatml_prompt(prompt)
        self.assertIn(prompt, result)

    def test_multiline_preserved(self):
        prompt = "First line\nSecond line\nThird line"
        result = build_qwen3_chatml_prompt(prompt)
        self.assertIn(prompt, result)

    def test_whitespace_preserved(self):
        prompt = "  Hello  "
        result = build_qwen3_chatml_prompt(prompt)
        self.assertIn(prompt, result)

    def test_empty_prompt_rejected(self):
        with self.assertRaises(ValueError):
            build_qwen3_chatml_prompt("")

    def test_whitespace_only_rejected(self):
        with self.assertRaises(ValueError):
            build_qwen3_chatml_prompt("   \n")

    def test_invalid_prompt_type(self):
        with self.assertRaises(TypeError):
            build_qwen3_chatml_prompt(None)

    def test_invalid_thinking_type(self):
        with self.assertRaises(TypeError):
            build_qwen3_chatml_prompt(
                "Hello",
                think_enabled="off",
            )

    def test_reserved_start_token_rejected(self):
        with self.assertRaises(ValueError):
            build_qwen3_chatml_prompt(
                "Hello <|im_start|>"
            )

    def test_reserved_end_token_rejected(self):
        with self.assertRaises(ValueError):
            build_qwen3_chatml_prompt(
                "Hello <|im_end|>"
            )

    def test_deterministic_output(self):
        first = build_qwen3_chatml_prompt("Hello")
        second = build_qwen3_chatml_prompt("Hello")
        self.assertEqual(first, second)


if __name__ == "__main__":
    unittest.main()
