import io
import json
import unittest

from unittest.mock import patch

from workbench.coding_loop import generate_ollama


RESPONSE = {
    "response": "def example(): return True\n",
    "done": True,
    "done_reason": "stop",
    "eval_count": 10,
}


class ModelGenerationTests(unittest.TestCase):

    @patch("workbench.coding_loop.urllib.request.urlopen")
    def test_default_model(self, urlopen):
        urlopen.return_value.__enter__.return_value = (
            io.BytesIO(json.dumps(RESPONSE).encode("utf-8"))
        )

        generate_ollama("Example", 1)

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)

        self.assertEqual(payload["model"], "qwen3:8b")
        self.assertFalse(payload["think"])

    @patch("workbench.coding_loop.urllib.request.urlopen")
    def test_alternative_model(self, urlopen):
        urlopen.return_value.__enter__.return_value = (
            io.BytesIO(json.dumps(RESPONSE).encode("utf-8"))
        )

        generate_ollama(
            "Example",
            1,
            model="phi4:14b",
            supports_thinking=False,
        )

        request = urlopen.call_args.args[0]
        payload = json.loads(request.data)

        self.assertEqual(payload["model"], "phi4:14b")
        self.assertNotIn("think", payload)

        self.assertEqual(
            payload["options"]["temperature"],
            0,
        )

        self.assertEqual(
            payload["options"]["seed"],
            42,
        )

    @patch("workbench.coding_loop.urllib.request.urlopen")
    def test_invalid_model_rejected(self, urlopen):
        with self.assertRaises(ValueError):
            generate_ollama("Example", 1, model="")

        urlopen.assert_not_called()


if __name__ == "__main__":
    unittest.main()
