"""Tests for initial calibration admission."""

import hashlib
import json
import unittest

from workbench.calibration_admission import (
    GIB,
    evaluate_calibration_admission,
)


class CalibrationAdmissionTests(unittest.TestCase):

    def setUp(self):
        self.model = {
            "name": "example:8b",
            "digest": "a" * 64,
            "size_bytes": 5 * GIB,
            "format": "gguf",
            "architecture": "qwen3",
            "quantization": "Q4_K_M",
            "capabilities": ["completion", "thinking"],
            "context_length": 40960,
            "block_count": 36,
            "embedding_length": 4096,
            "attention_head_count": 32,
            "attention_head_count_kv": 8,
            "attention_key_length": 128,
            "attention_value_length": 128,
            "expert_count": None,
            "expert_used_count": None,
        }

        self.snapshot = {
            "free_ram_gib": 16.0,
            "dedicated_gpu_used_gib": 2.0,
            "gpu_capacity_gib": 16.0,
            "gpu_name": "AMD Radeon RX 7800 XT",
            "active_models": [],
            "missing_gpu_identities": [],
        }

        self.identity = {
            "model": self.model["name"],
            "digest": self.model["digest"],
            "ollama_version": "0.40.26",
        }

    def metadata(self):
        models = [self.model]

        payload = json.dumps(
            models,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")

        return {
            "models": models,
            "model_count": 1,
            "ollama_version": "0.40.26",
            "metadata_sha256": hashlib.sha256(payload).hexdigest(),
        }

    def evaluate(self, **kwargs):
        return evaluate_calibration_admission(
            self.metadata(),
            self.model["name"],
            self.snapshot,
            self.identity,
            **kwargs,
        )

    def assert_blocked(self, result):
        self.assertFalse(result["admitted"])
        self.assertEqual(result["mode"], "blocked")
        self.assertFalse(result["resource_profile_admitted"])
        self.assertTrue(result["reasons"])
        self.assertEqual(result["generation_requests"], 0)

    def test_small_unregistered_model_admitted(self):
        result = self.evaluate()

        self.assertTrue(result["admitted"])
        self.assertFalse(result["resource_profile_admitted"])
        self.assertEqual(result["generation_requests"], 0)

    def test_large_model_blocked(self):
        self.model["size_bytes"] = 7 * GIB
        self.assert_blocked(self.evaluate())

    def test_unknown_architecture_blocked(self):
        self.model["architecture"] = "unknown"
        self.assert_blocked(self.evaluate())

    def test_hybrid_architecture_blocked(self):
        self.model["architecture"] = "qwen35"
        self.assert_blocked(self.evaluate())

    def test_moe_blocked(self):
        self.model["expert_count"] = 128
        self.assert_blocked(self.evaluate())

    def test_identity_change_blocked(self):
        self.identity["digest"] = "b" * 64
        self.assert_blocked(self.evaluate())

    def test_version_change_blocked(self):
        self.identity["ollama_version"] = "different"
        self.assert_blocked(self.evaluate())

    def test_busy_runner_blocked(self):
        self.snapshot["active_models"] = ["other:8b"]
        self.assert_blocked(self.evaluate())

    def test_insufficient_ram_blocked(self):
        self.snapshot["free_ram_gib"] = 10.0
        self.assert_blocked(self.evaluate())

    def test_insufficient_vram_blocked(self):
        self.snapshot["dedicated_gpu_used_gib"] = 10.0
        self.assert_blocked(self.evaluate())

    def test_partial_gpu_coverage_increases_reserve(self):
        complete = self.evaluate()

        self.snapshot["missing_gpu_identities"] = [[0, 123]]

        partial = self.evaluate()

        self.assertTrue(partial["admitted"])
        self.assertTrue(partial["partial_gpu_counter_coverage"])

        self.assertAlmostEqual(
            partial["required_free_vram_gib"]
            - complete["required_free_vram_gib"],
            0.5,
        )

    def test_missing_gpu_coverage_blocked(self):
        self.snapshot["missing_gpu_identities"] = None
        self.assert_blocked(self.evaluate())

    def test_invalid_resource_measurement_blocked(self):
        self.snapshot["free_ram_gib"] = float("nan")
        self.assert_blocked(self.evaluate())

    def test_missing_attention_metadata_blocked(self):
        self.model["attention_head_count_kv"] = None
        self.assert_blocked(self.evaluate())

    def test_missing_capabilities_blocked(self):
        self.model["capabilities"] = None
        self.assert_blocked(self.evaluate())

    def test_generation_limit_blocked(self):
        self.assert_blocked(self.evaluate(generation_limit=128))

    def test_context_limit_blocked(self):
        self.assert_blocked(self.evaluate(context=8192))

    def test_tampered_metadata_rejected(self):
        metadata = self.metadata()
        metadata["metadata_sha256"] = "invalid"

        with self.assertRaises(ValueError):
            evaluate_calibration_admission(
                metadata,
                self.model["name"],
                self.snapshot,
                self.identity,
            )


if __name__ == "__main__":
    unittest.main()
