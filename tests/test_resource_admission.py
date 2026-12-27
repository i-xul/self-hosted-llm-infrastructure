"""Resource-aware model admission tests."""

import unittest
from unittest.mock import patch

from workbench.resource_admission import (
    MODEL_ESTIMATES,
    ResourceAdmissionError,
    ResourceSnapshot,
    estimate_requirements,
    evaluate_admission,
    generate_guarded_profile_local,
    select_admitted_models,
)


PRIMARY = "qwen3.6:27b-q4_K_M"
DEVSTRAL = "devstral-small-2:24b"
CODER30 = "qwen3-coder:30b-a3b-q4_K_M"
CODER32 = "qwen2.5-coder:32b-instruct-q4_K_M"


class ResourceAdmissionTests(unittest.TestCase):

    def test_all_benchmarked_large_models_registered(self):
        self.assertEqual(len(MODEL_ESTIMATES), 4)

    def test_primary_admitted_with_adequate_resources(self):
        snapshot = ResourceSnapshot(15.0, 0.5)
        self.assertTrue(
            evaluate_admission(PRIMARY, snapshot)["admitted"]
        )

    def test_primary_blocked_by_low_ram(self):
        snapshot = ResourceSnapshot(4.0, 0.5)
        self.assertFalse(
            evaluate_admission(PRIMARY, snapshot)["admitted"]
        )

    def test_primary_blocked_by_low_vram(self):
        snapshot = ResourceSnapshot(20.0, 4.0)
        self.assertFalse(
            evaluate_admission(PRIMARY, snapshot)["admitted"]
        )

    def test_devstral_requires_more_ram(self):
        snapshot = ResourceSnapshot(12.0, 0.5)
        self.assertFalse(
            evaluate_admission(DEVSTRAL, snapshot)["admitted"]
        )

    def test_coder30_requires_more_ram(self):
        snapshot = ResourceSnapshot(15.0, 0.5)
        self.assertFalse(
            evaluate_admission(CODER30, snapshot)["admitted"]
        )

    def test_coder32_requires_more_ram(self):
        snapshot = ResourceSnapshot(20.0, 0.5)
        self.assertFalse(
            evaluate_admission(CODER32, snapshot)["admitted"]
        )

    def test_existing_model_blocks_generation(self):
        snapshot = ResourceSnapshot(24.0, 0.5, ("other-model",))
        self.assertFalse(
            evaluate_admission(PRIMARY, snapshot)["admitted"]
        )

    def test_unknown_model_rejected(self):
        with self.assertRaises(ResourceAdmissionError):
            estimate_requirements("unknown-model")

    def test_invalid_measurement_rejected(self):
        snapshot = ResourceSnapshot(float("nan"), 0.5)
        with self.assertRaises(ResourceAdmissionError):
            evaluate_admission(PRIMARY, snapshot)

    def test_larger_context_requires_more_memory(self):
        normal = estimate_requirements(PRIMARY, 8192)
        larger = estimate_requirements(PRIMARY, 12288)

        for key in normal:
            self.assertGreater(larger[key], normal[key])

    def test_unsupported_context_rejected(self):
        with self.assertRaises(ResourceAdmissionError):
            estimate_requirements(PRIMARY, 40960)

    @patch("workbench.resource_admission.read_snapshot")
    def test_unsafe_fallback_models_filtered(self, snapshot):
        snapshot.return_value = ResourceSnapshot(12.0, 0.5)

        selected = select_admitted_models(
            [PRIMARY, DEVSTRAL, CODER30]
        )

        self.assertEqual(selected, [PRIMARY])

    @patch("workbench.resource_admission.read_snapshot")
    def test_model_order_preserved(self, snapshot):
        snapshot.return_value = ResourceSnapshot(28.0, 0.1)

        selected = select_admitted_models(
            [PRIMARY, DEVSTRAL, CODER30]
        )

        self.assertEqual(selected, [PRIMARY, DEVSTRAL, CODER30])

    @patch("workbench.resource_admission.read_snapshot")
    def test_no_admitted_models_rejected(self, snapshot):
        snapshot.return_value = ResourceSnapshot(1.0, 0.5)

        with self.assertRaises(ResourceAdmissionError):
            select_admitted_models([PRIMARY])

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.read_snapshot")
    def test_guard_allows_safe_generation(self, snapshot, generate):
        snapshot.return_value = ResourceSnapshot(15.0, 0.5)
        generate.return_value = {"done": True}

        result = generate_guarded_profile_local(
            PRIMARY,
            "Test prompt",
            num_ctx=8192,
            num_predict=2048,
        )

        self.assertTrue(result["done"])

        generate.assert_called_once_with(
            PRIMARY,
            "Test prompt",
            num_ctx=8192,
            num_predict=2048,
        )

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.read_snapshot")
    def test_guard_blocks_unsafe_generation(self, snapshot, generate):
        snapshot.return_value = ResourceSnapshot(1.0, 0.5)

        with self.assertRaises(ResourceAdmissionError):
            generate_guarded_profile_local(PRIMARY, "Test")

        generate.assert_not_called()

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.read_snapshot")
    def test_monitor_failure_blocks_generation(self, snapshot, generate):
        snapshot.side_effect = ResourceAdmissionError(
            "Monitoring unavailable"
        )

        with self.assertRaises(ResourceAdmissionError):
            generate_guarded_profile_local(PRIMARY, "Test")

        generate.assert_not_called()

    @patch("workbench.resource_admission.generate_profile_local")
    @patch("workbench.resource_admission.read_snapshot")
    def test_resources_rechecked_before_retry(self, snapshot, generate):
        snapshot.side_effect = [
            ResourceSnapshot(15.0, 0.5),
            ResourceSnapshot(1.0, 0.5),
        ]

        generate.return_value = {"done": True}

        generate_guarded_profile_local(PRIMARY, "First")

        with self.assertRaises(ResourceAdmissionError):
            generate_guarded_profile_local(
                PRIMARY,
                "Retry",
                num_ctx=12288,
            )

        generate.assert_called_once()


if __name__ == "__main__":
    unittest.main()
