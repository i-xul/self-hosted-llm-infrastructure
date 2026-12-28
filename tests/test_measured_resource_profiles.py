"""Measured resource profile candidate tests."""

import copy
import unittest

from workbench.calibration_registry import (
    content_digest,
    validate_evidence,
)

from workbench.model_calibration import summarize_measurements

from workbench.measured_resource_profiles import (
    build_profile_candidate,
    round_up,
)


class MeasuredResourceProfileTests(unittest.TestCase):

    def setUp(self):
        self.model = "example:8b"

        models = [{
            "name": self.model,
            "digest": "a" * 64,
            "context_length": 40960,
        }]

        self.metadata = {
            "models": models,
            "model_count": 1,
            "ollama_version": "test-version",
            "metadata_sha256": content_digest(models),
        }

        self.records = [
            self.make_record(1, 4.93, 5.44),
            self.make_record(2, 5.13, 5.86),
            self.make_record(3, 4.94, 5.64),
        ]

    def make_record(
        self,
        number,
        ram,
        vram,
        *,
        version="1.2.0",
        gpu_name="AMD Radeon RX 7800 XT",
        partial=True,
        active_count=3,
    ):
        baseline = {
            "free_ram_gib": 16.0,
            "dedicated_gpu_used_gib": 2.0,
            "gpu_capacity_gib": 15.8,
            "gpu_name": gpu_name,
            "active_models": [],
            "missing_gpu_identities": (
                [[0, 123]] if partial else []
            ),
        }

        active = {
            **baseline,
            "free_ram_gib": 16.0 - ram,
            "dedicated_gpu_used_gib": 2.0 + vram,
            "active_models": [self.model],
        }

        samples = [
            baseline,
            *[
                copy.deepcopy(active)
                for _ in range(active_count)
            ],
            copy.deepcopy(baseline),
        ]

        result = {
            "timestamp": f"test-run-{number}",
            "calibration_version": version,
            "calibration_mode": "bootstrap",
            "model": self.model,
            "model_identity": {
                "model": self.model,
                "digest": "a" * 64,
                "ollama_version": "test-version",
            },
            "metadata_sha256": self.metadata[
                "metadata_sha256"
            ],
            "context": 4096,
            "generation_limit": 64,
            "retention_seconds": 20,
            "retention_wait_seconds": 25,
            "sampling_interval_seconds": 2,
            "status": "measurement_completed",
            "response_correct": True,
            "model_identity_unchanged": True,
            "model_unloaded": True,
            "eligible_for_profile_update": False,
            "cloud_api_requests": 0,
            "error": None,
            "cleanup_error": None,
            "sampling_errors": [],
            "samples": samples,
            "measurements": summarize_measurements(
                samples,
                self.model,
            ),
        }

        return validate_evidence(
            result,
            self.metadata,
        )

    def build(self):
        return build_profile_candidate(
            self.metadata,
            self.records,
            self.model,
        )

    def test_stable_candidate(self):
        profile = self.build()

        self.assertEqual(
            profile["status"],
            "profile_candidate",
        )

        self.assertEqual(profile["estimated_ram_gib"], 6.5)
        self.assertEqual(profile["estimated_vram_gib"], 8.0)
        self.assertEqual(profile["required_free_ram_gib"], 9.5)
        self.assertEqual(profile["required_free_vram_gib"], 9.5)

        self.assertFalse(profile["production_admitted"])
        self.assertFalse(profile["admission_granted"])

    def test_insufficient_runs(self):
        self.records = self.records[:2]

        self.assertEqual(
            self.build()["status"],
            "insufficient_evidence",
        )

    def test_duplicate_runs_not_counted(self):
        self.records = [self.records[0]] * 3

        self.assertEqual(
            self.build()["eligible_runs"],
            1,
        )

    def test_unstable_ram(self):
        self.records[2] = self.make_record(3, 8.0, 5.64)

        self.assertEqual(
            self.build()["status"],
            "review_required",
        )

    def test_unstable_vram(self):
        self.records[2] = self.make_record(3, 4.94, 7.5)

        self.assertEqual(
            self.build()["status"],
            "review_required",
        )

    def test_mixed_protocols(self):
        self.records[2] = self.make_record(
            3,
            4.94,
            5.64,
            version="1.1.0",
        )

        self.assertEqual(
            self.build()["status"],
            "review_required",
        )

    def test_mixed_hardware(self):
        self.records[2] = self.make_record(
            3,
            4.94,
            5.64,
            gpu_name="Other GPU",
        )

        self.assertEqual(
            self.build()["status"],
            "review_required",
        )

    def test_insufficient_active_samples(self):
        self.records[2] = self.make_record(
            3,
            4.94,
            5.64,
            active_count=1,
        )

        self.assertEqual(
            self.build()["status"],
            "insufficient_evidence",
        )

    def test_complete_gpu_coverage(self):
        self.records = [
            self.make_record(i, 5.0, 5.86, partial=False)
            for i in range(1, 4)
        ]

        profile = self.build()

        self.assertEqual(profile["estimated_vram_gib"], 7.5)
        self.assertEqual(profile["partial_gpu_reserve_gib"], 0)

    def test_corrupted_evidence_rejected(self):
        self.records[0]["run_id"] = "invalid"

        with self.assertRaises(ValueError):
            self.build()

    def test_rounding(self):
        self.assertEqual(round_up(6.41), 6.5)

        with self.assertRaises(ValueError):
            round_up(float("nan"))


if __name__ == "__main__":
    unittest.main()
