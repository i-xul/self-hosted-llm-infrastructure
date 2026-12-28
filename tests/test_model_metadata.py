"""Tests for automatic local model metadata collection."""

import unittest

from copy import deepcopy

from workbench.model_metadata import (
    collect_metadata,
    inventory,
    normalize_model_metadata,
)


class ModelMetadataTests(unittest.TestCase):

    def setUp(self):
        self.model = {
            "name": "test:8b",
            "digest": "a" * 64,
            "size": 5 * 1024 ** 3,
            "details": {
                "format": "gguf",
                "family": "qwen3",
                "parameter_size": "8.2B",
                "quantization_level": "Q4_K_M",
            },
        }

        self.show = {
            "capabilities": [
                "completion", "thinking", "tools"
            ],
            "model_info": {
                "general.architecture": "qwen3",
                "general.parameter_count": 8190000000,
                "qwen3.context_length": 40960,
                "qwen3.block_count": 36,
                "qwen3.embedding_length": 4096,
                "qwen3.attention.head_count": 32,
                "qwen3.attention.head_count_kv": 8,
                "qwen3.attention.key_length": 128,
                "qwen3.attention.value_length": 128,
            },
        }

        self.models = [self.model]
        self.calls = []
        self.version = "test-version"

    def request(self, endpoint, payload=None):
        self.calls.append(endpoint)

        if endpoint == "/api/version":
            return {"version": self.version}

        if endpoint == "/api/tags":
            return {"models": deepcopy(self.models)}

        if endpoint == "/api/show":
            return deepcopy(self.show)

        raise AssertionError("Unexpected endpoint.")

    def test_complete_metadata(self):
        report = collect_metadata(request=self.request)
        model = report["models"][0]

        self.assertEqual(model["context_length"], 40960)
        self.assertEqual(model["block_count"], 36)
        self.assertEqual(model["attention_head_count_kv"], 8)
        self.assertEqual(model["quantization"], "Q4_K_M")
        self.assertEqual(model["size_gib"], 5)
        self.assertTrue(model["supports_thinking"])
        self.assertTrue(model["supports_tools"])
        self.assertEqual(model["parameter_count"], 8190000000)
        self.assertEqual(len(report["metadata_sha256"]), 64)

    def test_missing_metadata_is_unknown(self):
        self.show = {}
        report = collect_metadata(request=self.request)
        model = report["models"][0]

        self.assertIsNone(model["context_length"])
        self.assertIsNone(model["parameter_count"])
        self.assertIsNone(model["supports_thinking"])

    def test_unknown_model_rejected(self):
        with self.assertRaises(ValueError):
            collect_metadata(
                ["unknown:latest"],
                request=self.request,
            )

        self.assertNotIn("/api/show", self.calls)

    def test_remote_models_excluded(self):
        self.models.append({
            "name": "remote:cloud",
            "size": 0,
            "remote_host": "example.invalid",
        })

        result = inventory(self.request)

        self.assertEqual(list(result), ["test:8b"])

    def test_changed_model_identity_rejected(self):
        def changed_request(endpoint, payload=None):
            result = self.request(endpoint, payload)

            if endpoint == "/api/show":
                self.model["digest"] = "b" * 64

            return result

        with self.assertRaises(RuntimeError):
            collect_metadata(request=changed_request)

    def test_duplicate_model_rejected(self):
        self.models.append(deepcopy(self.model))

        with self.assertRaises(RuntimeError):
            inventory(self.request)

    def test_no_generation_endpoints(self):
        result = collect_metadata(request=self.request)

        self.assertTrue(set(self.calls).issubset({
            "/api/version",
            "/api/tags",
            "/api/show",
        }))

        self.assertEqual(result["generation_requests"], 0)
        self.assertEqual(result["cloud_api_requests"], 0)

    def test_architecture_specific_head_arrays(self):
        self.show["model_info"][
            "qwen3.attention.head_count_kv"
        ] = [8, 8, 0, 8]

        result = collect_metadata(request=self.request)

        self.assertEqual(
            result["models"][0]["attention_head_count_kv"],
            [8, 8, 0, 8],
        )


if __name__ == "__main__":
    unittest.main()
