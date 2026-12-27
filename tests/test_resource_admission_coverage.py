"""Partial GPU counter coverage tests."""

import unittest

from workbench.windows_gpu import (
    GPUAdapter,
    counter_measurement_for_adapter,
)

from workbench.resource_admission import (
    ResourceSnapshot,
    evaluate_admission,
)


GPU = GPUAdapter(
    name="AMD Radeon RX 7800 XT",
    vendor_id=0x1002,
    dedicated_bytes=16 * 1024**3,
    luid_high=0,
    luid_low=1,
    aliases=((0, 2),),
)

COUNTER = {
    "name": "luid_0x0_0x1_phys_0",
    "dedicated_bytes": 1000,
}

MODEL = "qwen3.6:27b-q4_K_M"


class GPUCounterCoverageTests(unittest.TestCase):

    def test_partial_coverage_reported(self):
        result = counter_measurement_for_adapter(
            GPU, [COUNTER], allow_partial=True
        )

        self.assertFalse(result["complete"])
        self.assertEqual(result["dedicated_bytes"], 1000)
        self.assertEqual(result["missing_identities"], ((0, 2),))

    def test_no_counters_still_rejected(self):
        with self.assertRaises(RuntimeError):
            counter_measurement_for_adapter(
                GPU, [], allow_partial=True
            )

    def test_unrelated_counter_rejected(self):
        other = {
            "name": "luid_0x0_0x3_phys_0",
            "dedicated_bytes": 1000,
        }

        with self.assertRaises(RuntimeError):
            counter_measurement_for_adapter(
                GPU, [other], allow_partial=True
            )

    def test_duplicate_counter_still_rejected(self):
        with self.assertRaises(RuntimeError):
            counter_measurement_for_adapter(
                GPU,
                [COUNTER, COUNTER],
                allow_partial=True,
            )

    def test_partial_coverage_increases_reserve(self):
        normal = evaluate_admission(
            MODEL, ResourceSnapshot(20.0, 0.5)
        )

        partial = evaluate_admission(
            MODEL,
            ResourceSnapshot(
                20.0,
                0.5,
                missing_gpu_identities=((0, 2),),
            ),
        )

        difference = (
            partial["requirements"]["required_free_vram_gib"]
            - normal["requirements"]["required_free_vram_gib"]
        )

        self.assertAlmostEqual(difference, 0.25)
        self.assertEqual(
            partial["gpu_counter_coverage"],
            "partial",
        )


if __name__ == "__main__":
    unittest.main()
