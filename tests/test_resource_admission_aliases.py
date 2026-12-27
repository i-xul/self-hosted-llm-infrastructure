"""Physical GPU and multiple DXGI identity tests."""

import unittest

from workbench.windows_gpu import (
    GPUAdapter,
    choose_target_adapter,
    dedicated_usage_for_adapter,
)


GIB = 1024 ** 3

FIRST = GPUAdapter(
    "AMD Radeon RX 7800 XT",
    0x1002,
    16 * GIB,
    0,
    1,
)

SECOND = GPUAdapter(
    "AMD Radeon RX 7800 XT",
    0x1002,
    16 * GIB,
    0,
    2,
)

INTEGRATED = GPUAdapter(
    "AMD Radeon Graphics",
    0x1002,
    GIB,
    0,
    3,
)


class GPUAliasTests(unittest.TestCase):

    def test_verified_aliases_accepted(self):
        gpu = choose_target_adapter(
            [FIRST, SECOND, INTEGRATED],
            verified_controller_count=1,
        )

        self.assertEqual(gpu.aliases, ((0, 2),))

    def test_capacity_counted_once(self):
        gpu = choose_target_adapter(
            [FIRST, SECOND],
            verified_controller_count=1,
        )

        self.assertEqual(gpu.dedicated_bytes, 16 * GIB)

    def test_unverified_aliases_rejected(self):
        with self.assertRaises(RuntimeError):
            choose_target_adapter([FIRST, SECOND])

    def test_multiple_physical_controllers_rejected(self):
        with self.assertRaises(RuntimeError):
            choose_target_adapter(
                [FIRST, SECOND],
                verified_controller_count=2,
            )

    def test_inconsistent_capacity_rejected(self):
        other = GPUAdapter(
            FIRST.name,
            0x1002,
            8 * GIB,
            0,
            2,
        )

        with self.assertRaises(RuntimeError):
            choose_target_adapter(
                [FIRST, other],
                verified_controller_count=1,
            )

    def test_alias_memory_combined(self):
        gpu = choose_target_adapter(
            [FIRST, SECOND],
            verified_controller_count=1,
        )

        counters = [
            {
                "name": "luid_0x0_0x1_phys_0",
                "dedicated_bytes": 1000,
            },
            {
                "name": "luid_0x0_0x2_phys_0",
                "dedicated_bytes": 2000,
            },
            {
                "name": "luid_0x0_0x3_phys_0",
                "dedicated_bytes": 9000,
            },
        ]

        self.assertEqual(
            dedicated_usage_for_adapter(gpu, counters),
            3000,
        )

    def test_missing_alias_counter_rejected(self):
        gpu = choose_target_adapter(
            [FIRST, SECOND],
            verified_controller_count=1,
        )

        counters = [
            {
                "name": "luid_0x0_0x1_phys_0",
                "dedicated_bytes": 1000,
            },
        ]

        with self.assertRaises(RuntimeError):
            dedicated_usage_for_adapter(gpu, counters)


if __name__ == "__main__":
    unittest.main()
