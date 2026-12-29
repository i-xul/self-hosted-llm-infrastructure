"""Workload calibration evidence validation tests."""

import unittest

from workbench.evaluation_workload_calibration import (
    assess_measurement,
    build_payload,
)


def response(**changes):
    values = {
        "done": True,
        "done_reason": "length",
        "prompt_eval_count": 4600,
        "eval_count": 2048,
    }

    values.update(changes)

    return values


def measurements(**changes):
    values = {
        "active_model_samples": 10,
        "competing_models": [],
        "minimum_free_ram_gib": 8.0,
        "gpu_capacity_gib": 16.0,
        "observed_peak_gpu_used_gib": 11.0,
        "partial_gpu_counter_coverage": False,
    }

    values.update(changes)

    return values


class WorkloadCalibrationTests(unittest.TestCase):

    def test_complete_measurement(self):
        self.assertEqual(
            assess_measurement(response(), measurements()),
            [],
        )

    def test_short_prompt_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(prompt_eval_count=50),
                measurements(),
            )
        )

    def test_short_generation_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(eval_count=64),
                measurements(),
            )
        )

    def test_excess_generation_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(eval_count=2049),
                measurements(),
            )
        )

    def test_missing_active_samples_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(),
                measurements(active_model_samples=0),
            )
        )

    def test_competing_model_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(),
                measurements(competing_models=["other"]),
            )
        )

    def test_low_ram_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(),
                measurements(minimum_free_ram_gib=2.0),
            )
        )

    def test_partial_gpu_coverage_reserve(self):
        self.assertTrue(
            assess_measurement(
                response(),
                measurements(
                    observed_peak_gpu_used_gib=14.2,
                    partial_gpu_counter_coverage=True,
                ),
            )
        )

    def test_partial_generation_budget_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(eval_count=1500),
                measurements(),
            )
        )

    def test_normal_early_stop_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(done_reason="stop"),
                measurements(),
            )
        )

    def test_context_overflow_rejected(self):
        self.assertTrue(
            assess_measurement(
                response(prompt_eval_count=7000),
                measurements(),
            )
        )

    def test_structured_workload(self):
        payload = build_payload({
            "name": "qwen3:8b",
            "capabilities": ["completion", "thinking"],
        })

        prompt = payload["prompt"]

        self.assertIn("001|node-001|", prompt)
        self.assertIn("180|node-180|", prompt)
        self.assertIn("memory_usage_megabytes", prompt)

    def test_payload_settings(self):
        payload = build_payload({
            "name": "qwen3:8b",
            "capabilities": ["completion", "thinking"],
        })

        self.assertEqual(payload["options"]["num_ctx"], 8192)
        self.assertEqual(payload["options"]["num_predict"], 2048)
        self.assertFalse(payload["think"])
        self.assertFalse(payload["stream"])


if __name__ == "__main__":
    unittest.main()
