"""GPU-specific monitoring and mixed-memory admission tests."""

import unittest

from workbench.windows_gpu import (
    GPUAdapter,
    choose_target_adapter,
    dedicated_usage_for_adapter,
)

from workbench.resource_admission import (
    ResourceSnapshot,
    evaluate_admission,
)


GIB = 1024 ** 3

PRIMARY = "qwen3.6:27b-q4_K_M"

GPU = GPUAdapter(
    "AMD Radeon RX 7800 XT",
    0x1002,
    16 * GIB,
    0,
    123,
)

INTEGRATED = GPUAdapter(
    "AMD Radeon(TM) Graphics",
    0x1002,
    GIB,
    0,
    456,
)


class ResourceAdmissionV2Tests(unittest.TestCase):

    def test_discrete_gpu_selected(self):
        self.assertEqual(
            choose_target_adapter([INTEGRATED, GPU]),
            GPU,
        )

    def test_missing_target_rejected(self):
        with self.assertRaises(RuntimeError):
            choose_target_adapter([INTEGRATED])

    def test_ambiguous_target_rejected(self):
        with self.assertRaises(RuntimeError):
            choose_target_adapter([GPU, GPU])

    def test_integrated_gpu_memory_excluded(self):
        counters = [
            {
                "name": "luid_0x00000000_0x0000007b_phys_0",
                "dedicated_bytes": 1000,
            },
            {
                "name": "luid_0x00000000_0x000001c8_phys_0",
                "dedicated_bytes": 9000,
            },
        ]

        self.assertEqual(
            dedicated_usage_for_adapter(GPU, counters),
            1000,
        )

    def test_missing_gpu_counter_rejected(self):
        with self.assertRaises(RuntimeError):
            dedicated_usage_for_adapter(GPU, [])

    def test_duplicate_gpu_counter_rejected(self):
        counter = {
            "name": "luid_0x00000000_0x0000007b_phys_0",
            "dedicated_bytes": 1000,
        }

        with self.assertRaises(RuntimeError):
            dedicated_usage_for_adapter(
                GPU, [counter, counter]
            )

    def test_normal_admission(self):
        snapshot = ResourceSnapshot(20.0, 0.5)

        result = evaluate_admission(PRIMARY, snapshot)

        self.assertTrue(result["admitted"])
        self.assertEqual(result["admission_mode"], "normal")

    def test_mixed_admission_with_adequate_ram(self):
        snapshot = ResourceSnapshot(20.32, 2.42)

        result = evaluate_admission(PRIMARY, snapshot)

        self.assertTrue(result["admitted"])
        self.assertEqual(
            result["admission_mode"],
            "mixed_estimate",
        )
        self.assertGreater(
            result["estimated_extra_ram_gib"], 0
        )

    def test_mixed_admission_blocked_by_ram(self):
        snapshot = ResourceSnapshot(8.5, 2.42)

        result = evaluate_admission(PRIMARY, snapshot)

        self.assertFalse(result["admitted"])
        self.assertEqual(result["admission_mode"], "blocked")

    def test_actual_gpu_capacity_used(self):
        snapshot = ResourceSnapshot(
            20.0,
            0.5,
            gpu_capacity_gib=8.0,
        )

        result = evaluate_admission(PRIMARY, snapshot)

        self.assertFalse(result["admitted"])
        self.assertEqual(result["gpu_capacity_gib"], 8.0)

    def test_excessive_vram_shortfall_blocked(self):
        snapshot = ResourceSnapshot(28.0, 8.0)

        result = evaluate_admission(PRIMARY, snapshot)

        self.assertFalse(result["admitted"])


if __name__ == "__main__":
    unittest.main()
