"""Tests for preliminary resource estimation."""

import hashlib
import json
import unittest

from workbench.model_resource_estimator import (
    GIB,
    build_estimates,
    estimate_kv_cache,
    estimate_model,
)


class ResourceEstimatorTests(unittest.TestCase):

    def setUp(self):
        self.model = {
            "name": "test:8b",
            "digest": "a" * 64,
            "architecture": "qwen3",
            "size_bytes": 5 * GIB,
            "context_length": 40960,
            "block_count": 36,
            "embedding_length": 4096,
            "attention_head_count": 32,
            "attention_head_count_kv": 8,
            "attention_key_length": 128,
            "attention_value_length": 128,
        }

        self.snapshot = {
            "gpu_capacity_gib": 16,
            "dedicated_gpu_used_gib": 2,
            "free_ram_gib": 20,
            "active_models": [],
        }

    def test_exact_fp16_cache_calculation(self):
        result = estimate_kv_cache(self.model, 8192)

        expected = 36 * 8 * 256 * 8192 * 2

        self.assertEqual(
            result["kv_cache_bytes"],
            expected,
        )

    def test_context_scaling(self):
        low = estimate_kv_cache(self.model, 4096)
        high = estimate_kv_cache(self.model, 8192)

        self.assertEqual(
            high["kv_cache_bytes"],
            low["kv_cache_bytes"] * 2,
        )

    def test_fallback_head_dimension(self):
        self.model["architecture"] = "llama"
        self.model["attention_key_length"] = None
        self.model["attention_value_length"] = None

        result = estimate_kv_cache(self.model, 8192)

        self.assertEqual(
            result["kv_cache_bytes"],
            36 * 8 * 256 * 8192 * 2,
        )

    def test_hybrid_layer_metadata(self):
        self.model["architecture"] = "qwen35"
        self.model["block_count"] = 4

        self.model["attention_head_count_kv"] = [
            0, 0, 0, 4
        ]

        result = estimate_model(
            self.model,
            8192,
            self.snapshot,
        )

        self.assertEqual(
            result["kv_cache_status"],
            "partial_hybrid",
        )

        self.assertFalse(result["admission_granted"])

    def test_missing_metadata_not_zero(self):
        self.model["attention_head_count_kv"] = None

        result = estimate_model(
            self.model,
            8192,
            self.snapshot,
        )

        self.assertIsNone(result["kv_cache_gib"])
        self.assertIsNone(result["full_gpu_scenario_gib"])

    def test_moe_uses_full_payload(self):
        self.model["architecture"] = "qwen3moe"
        self.model["expert_count"] = 128
        self.model["expert_used_count"] = 8
        self.model["size_bytes"] = 18 * GIB

        result = estimate_model(
            self.model,
            8192,
            self.snapshot,
        )

        self.assertEqual(result["model_payload_gib"], 18)
        self.assertGreater(result["potential_spill_gib"], 0)

    def test_estimate_never_grants_admission(self):
        result = estimate_model(
            self.model,
            8192,
            self.snapshot,
        )

        self.assertFalse(result["admission_granted"])
        self.assertTrue(result["calibration_required"])

    def test_context_above_model_limit_rejected(self):
        with self.assertRaises(ValueError):
            estimate_model(
                self.model,
                50000,
                self.snapshot,
            )

    def test_metadata_integrity(self):
        models = [self.model]

        digest = hashlib.sha256(
            json.dumps(
                models,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=True,
            ).encode("utf-8")
        ).hexdigest()

        metadata = {
            "models": models,
            "model_count": 1,
            "metadata_sha256": digest,
            "ollama_version": "test",
        }

        result = build_estimates(
            metadata,
            self.snapshot,
            (4096, 8192, 12288),
        )

        self.assertEqual(result["estimate_count"], 3)

        metadata["metadata_sha256"] = "invalid"

        with self.assertRaises(ValueError):
            build_estimates(
                metadata,
                self.snapshot,
                (8192,),
            )


if __name__ == "__main__":
    unittest.main()
