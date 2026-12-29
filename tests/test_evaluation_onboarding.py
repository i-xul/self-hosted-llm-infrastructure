"""Tests for conservative benchmark workload onboarding."""

import hashlib
import json
import unittest

from workbench.evaluation_onboarding import (
    plan_installed_models,
    plan_model_onboarding,
)
from workbench.resource_admission import ResourceSnapshot


MODEL = "new-local-model:8b"


def make_metadata(**changes):
    model = {
        "name": MODEL,
        "digest": "a" * 64,
        "architecture": "qwen3",
        "format": "gguf",
        "quantization": "Q4_K_M",
        "size_bytes": 5 * 1024 ** 3,
        "context_length": 40960,
        "capabilities": ["completion", "thinking"],
        "block_count": 32,
        "embedding_length": 4096,
        "attention_head_count": 32,
        "attention_head_count_kv": 8,
        "attention_key_length": 128,
        "attention_value_length": 128,
        "expert_count": None,
        "expert_used_count": None,
    }

    model.update(changes)

    models = [model]

    digest = hashlib.sha256(
        json.dumps(
            models,
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=True,
        ).encode("utf-8")
    ).hexdigest()

    return {
        "models": models,
        "model_count": 1,
        "metadata_sha256": digest,
        "ollama_version": "test-version",
    }


def snapshot(**changes):
    values = {
        "free_ram_gib": 25.0,
        "dedicated_gpu_used_gib": 1.0,
        "gpu_capacity_gib": 16.0,
    }

    values.update(changes)

    return ResourceSnapshot(**values)


class OnboardingTests(unittest.TestCase):

    def test_unknown_model_can_qualify_for_calibration(self):
        result = plan_model_onboarding(
            make_metadata(), MODEL, snapshot()
        )

        self.assertEqual(
            result["status"],
            "workload_calibration_candidate",
        )
        self.assertTrue(result["candidate_for_calibration"])
        self.assertFalse(result["existing_profile"])
        self.assertFalse(result["production_authorized"])
        self.assertFalse(result["generation_authorized"])
        self.assertEqual(result["context"], 8192)
        self.assertEqual(result["generation_limit"], 2048)

    def test_low_ram_blocks_model(self):
        result = plan_model_onboarding(
            make_metadata(),
            MODEL,
            snapshot(free_ram_gib=5),
        )
        self.assertEqual(result["status"], "blocked")

    def test_low_vram_blocks_model(self):
        result = plan_model_onboarding(
            make_metadata(),
            MODEL,
            snapshot(dedicated_gpu_used_gib=12),
        )
        self.assertEqual(result["status"], "blocked")

    def test_diagnostic_fit_does_not_guarantee_benchmark_fit(self):
        result = plan_model_onboarding(
            make_metadata(),
            MODEL,
            snapshot(dedicated_gpu_used_gib=6.25),
        )
        self.assertTrue(
            result["diagnostic_preflight"]["admitted"]
        )
        self.assertEqual(result["status"], "blocked")

    def test_active_model_blocks_onboarding(self):
        result = plan_model_onboarding(
            make_metadata(),
            MODEL,
            snapshot(active_models=("another-model",)),
        )
        self.assertEqual(result["status"], "blocked")

    def test_unsupported_architecture_blocked(self):
        result = plan_model_onboarding(
            make_metadata(architecture="unknown"),
            MODEL,
            snapshot(),
        )
        self.assertEqual(result["status"], "blocked")

    def test_oversized_new_model_blocked(self):
        result = plan_model_onboarding(
            make_metadata(size_bytes=20 * 1024 ** 3),
            MODEL,
            snapshot(),
        )
        self.assertEqual(result["status"], "blocked")

    def test_insufficient_model_context_blocked(self):
        result = plan_model_onboarding(
            make_metadata(context_length=4096),
            MODEL,
            snapshot(),
        )
        self.assertEqual(result["status"], "blocked")

    def test_existing_profile_preserved(self):
        name = "qwen3.6:27b-q4_K_M"

        result = plan_model_onboarding(
            make_metadata(name=name),
            name,
            snapshot(),
        )

        self.assertTrue(result["existing_profile"])
        self.assertEqual(
            result["status"],
            "existing_profile_ready",
        )
        self.assertFalse(result["generation_authorized"])

    def test_metadata_integrity_failure(self):
        metadata = make_metadata()
        metadata["models"][0]["size_bytes"] = 1

        with self.assertRaises(ValueError):
            plan_model_onboarding(
                metadata, MODEL, snapshot()
            )

    def test_inventory_report(self):
        result = plan_installed_models(
            make_metadata(), snapshot()
        )

        self.assertEqual(result["model_count"], 1)
        self.assertEqual(result["generation_requests"], 0)
        self.assertEqual(result["cloud_api_requests"], 0)
        self.assertFalse(result["generation_authorized"])


if __name__ == "__main__":
    unittest.main()
