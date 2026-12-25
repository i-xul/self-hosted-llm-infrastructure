import hashlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(
    0,
    str(Path(__file__).resolve().parents[1] / "benchmarks"),
)

from lib.controlled import (
    build_ollama_raw_payload,
    build_llama_cpp_raw_payload,
    call_controlled,
    normalize_llama_cpp_raw,
    sampling_parameters,
)


OLLAMA_RESPONSE = {
    "model": "qwen3:8b",
    "response": "Hello!",
    "done": True,
    "done_reason": "stop",
    "eval_count": 10,
    "eval_duration": 100_000_000,
}

LLAMA_RESPONSE = {
    "content": "Hello!",
    "stop": True,
    "stop_type": "eos",
    "tokens_predicted": 10,
    "tokens_cached": 0,
    "timings": {
        "prompt_n": 15,
        "prompt_ms": 50.0,
        "predicted_n": 10,
        "predicted_ms": 100.0,
        "cache_n": 0,
    },
}


class ControlledAPITests(unittest.TestCase):

    def call_engine(self, engine, response):
        url = (
            "http://127.0.0.1:11434/api/generate"
            if engine == "ollama"
            else "http://127.0.0.1:8081/completion"
        )

        body = io.BytesIO(
            json.dumps(response).encode("utf-8")
        )

        with patch(
            "lib.controlled.urllib.request.urlopen",
            return_value=body,
        ) as mock:
            result = call_controlled(
                engine=engine,
                api_url=url,
                model="qwen3:8b",
                prompt="Hello",
                think_enabled=False,
                timeout=10,
            )

        request = mock.call_args.args[0]
        payload = json.loads(request.data)

        self.assertEqual(request.full_url, url)
        self.assertEqual(request.get_method(), "POST")
        self.assertEqual(
            mock.call_args.kwargs["timeout"],
            10,
        )

        return result, payload

    def test_ollama_raw_enabled(self):
        payload = build_ollama_raw_payload(
            model="qwen3:8b",
            formatted_prompt="test",
        )
        self.assertIs(payload["raw"], True)
        self.assertIs(payload["stream"], False)
        self.assertNotIn("think", payload)

    def test_llama_cpp_raw_payload(self):
        payload = build_llama_cpp_raw_payload(
            formatted_prompt="test",
        )
        self.assertEqual(payload["prompt"], "test")
        self.assertNotIn("messages", payload)
        self.assertIs(payload["cache_prompt"], False)
        self.assertIs(payload["stream"], False)

    def test_shared_sampling_parameters(self):
        ollama = build_ollama_raw_payload(
            model="qwen3:8b",
            formatted_prompt="test",
        )
        llama = build_llama_cpp_raw_payload(
            formatted_prompt="test",
        )

        for key, value in sampling_parameters().items():
            self.assertEqual(
                ollama["options"][key],
                value,
            )
            self.assertEqual(llama[key], value)

    def test_generation_limits(self):
        ollama = build_ollama_raw_payload(
            model="qwen3:8b",
            formatted_prompt="test",
        )
        llama = build_llama_cpp_raw_payload(
            formatted_prompt="test",
        )

        self.assertEqual(
            ollama["options"]["num_predict"],
            llama["n_predict"],
        )
        self.assertEqual(
            ollama["options"]["num_ctx"],
            4096,
        )

    def test_ollama_http_request(self):
        result, payload = self.call_engine(
            "ollama",
            OLLAMA_RESPONSE,
        )
        self.assertEqual(result["response"], "Hello!")
        self.assertIs(payload["raw"], True)

    def test_llama_cpp_http_request(self):
        result, payload = self.call_engine(
            "llama.cpp",
            LLAMA_RESPONSE,
        )
        self.assertEqual(result["response"], "Hello!")
        self.assertNotIn("messages", payload)

    def test_identical_prompt_and_hash(self):
        ollama, ollama_payload = self.call_engine(
            "ollama",
            OLLAMA_RESPONSE,
        )
        llama, llama_payload = self.call_engine(
            "llama.cpp",
            LLAMA_RESPONSE,
        )

        self.assertEqual(
            ollama_payload["prompt"],
            llama_payload["prompt"],
        )

        expected = hashlib.sha256(
            ollama_payload["prompt"].encode("utf-8")
        ).hexdigest()

        self.assertEqual(
            ollama["controlled_metadata"]["prompt_sha256"],
            expected,
        )
        self.assertEqual(
            llama["controlled_metadata"]["prompt_sha256"],
            expected,
        )

    def test_llama_cpp_duration_conversion(self):
        result = normalize_llama_cpp_raw(
            LLAMA_RESPONSE,
            model="test",
        )
        self.assertEqual(
            result["prompt_eval_duration"],
            50_000_000,
        )
        self.assertEqual(
            result["eval_duration"],
            100_000_000,
        )
        self.assertEqual(result["eval_count"], 10)

    def test_missing_durations_preserved(self):
        result = normalize_llama_cpp_raw(
            {"content": "", "stop": True},
            model="test",
        )
        self.assertIsNone(result["total_duration"])
        self.assertIsNone(result["load_duration"])
        self.assertIsNone(result["eval_duration"])

    def test_cache_metadata_preserved(self):
        result = normalize_llama_cpp_raw(
            LLAMA_RESPONSE,
            model="test",
        )
        self.assertEqual(
            result["llama_cpp_metadata"]["timings"]["cache_n"],
            0,
        )

    def test_client_duration_recorded(self):
        result, _ = self.call_engine(
            "ollama",
            OLLAMA_RESPONSE,
        )
        self.assertGreater(
            result["controlled_metadata"]["client_duration_ns"],
            0,
        )

    def test_incomplete_ollama_response_rejected(self):
        with self.assertRaises(RuntimeError):
            self.call_engine(
                "ollama",
                {"done": False},
            )

    def test_incomplete_llama_cpp_response_rejected(self):
        with self.assertRaises(RuntimeError):
            self.call_engine(
                "llama.cpp",
                {"content": "test", "stop": False},
            )

    def test_unsupported_engine_rejected(self):
        with self.assertRaises(ValueError):
            call_controlled(
                engine="unsupported",
                api_url="http://127.0.0.1",
                model="test",
                prompt="Hello",
                think_enabled=False,
                timeout=10,
            )

    def test_sampling_parameters_are_independent(self):
        first = sampling_parameters()
        first["stop"].append("test")
        second = sampling_parameters()
        self.assertNotIn("test", second["stop"])


if __name__ == "__main__":
    unittest.main()
