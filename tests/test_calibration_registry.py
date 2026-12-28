"""Regression tests for calibration evidence persistence."""

import tempfile
import unittest

from copy import deepcopy
from pathlib import Path

from workbench.calibration_registry import (
    content_digest,
    read_registry,
    register_calibrations,
    registry_summary,
    validate_evidence,
)

from workbench.model_calibration import summarize_measurements


class CalibrationRegistryTests(unittest.TestCase):

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)

        self.path = (
            Path(directory.name) / "registry.sqlite3"
        )

        model = {
            "name": "test:8b",
            "digest": "a" * 64,
            "context_length": 32768,
        }

        self.metadata = {
            "models": [model],
            "model_count": 1,
            "metadata_sha256": content_digest([model]),
            "ollama_version": "test-version",
        }

        baseline = {
            "free_ram_gib": 20,
            "dedicated_gpu_used_gib": 2,
            "gpu_capacity_gib": 16,
            "active_models": [],
        }

        active = {
            **baseline,
            "free_ram_gib": 15,
            "dedicated_gpu_used_gib": 12,
            "active_models": ["test:8b"],
        }

        samples = [baseline, active, baseline]

        self.result = {
            "model": "test:8b",
            "model_identity": {
                "model": "test:8b",
                "digest": "a" * 64,
                "ollama_version": "test-version",
            },
            "metadata_sha256":
                self.metadata["metadata_sha256"],
            "context": 4096,
            "calibration_version": "1.1.0",
            "status": "measurement_completed",
            "response_correct": True,
            "model_identity_unchanged": True,
            "model_unloaded": True,
            "eligible_for_profile_update": False,
            "cloud_api_requests": 0,
            "samples": samples,
            "measurements": summarize_measurements(
                samples,
                "test:8b",
            ),
        }

    def register(self, *results):
        return register_calibrations(
            self.path,
            results,
            self.metadata,
        )

    def test_completed_evidence_registered(self):
        imported = self.register(self.result)

        self.assertEqual(imported["inserted"], 1)

        records = read_registry(self.path)

        self.assertEqual(len(records), 1)
        self.assertEqual(
            records[0]["evidence_status"],
            "observed_only",
        )

    def test_duplicate_import_is_idempotent(self):
        self.register(self.result)

        imported = self.register(self.result)

        self.assertEqual(imported["inserted"], 0)
        self.assertEqual(imported["duplicates"], 1)

        self.assertEqual(
            registry_summary(self.path)["calibration_count"],
            1,
        )

    def test_incomplete_measurement_preserved(self):
        incomplete = deepcopy(self.result)
        incomplete["status"] = "insufficient_measurements"

        self.register(incomplete, self.result)

        summary = registry_summary(self.path)

        self.assertEqual(summary["calibration_count"], 2)
        self.assertEqual(summary["completed_measurements"], 1)
        self.assertEqual(summary["incomplete_measurements"], 1)

    def test_measurement_integrity(self):
        self.result["measurements"][
            "active_model_samples"
        ] = 100

        with self.assertRaises(ValueError):
            self.register(self.result)

    def test_model_digest_mismatch(self):
        self.result["model_identity"]["digest"] = "b" * 64

        with self.assertRaises(ValueError):
            self.register(self.result)

    def test_invalid_completed_evidence(self):
        self.result["model_unloaded"] = False

        with self.assertRaises(ValueError):
            self.register(self.result)

    def test_batch_validation_before_insertion(self):
        invalid = deepcopy(self.result)
        invalid["context"] = -1

        with self.assertRaises(ValueError):
            self.register(self.result, invalid)

        self.assertFalse(self.path.exists())

    def test_no_automatic_profile_admission(self):
        entry = validate_evidence(
            self.result,
            self.metadata,
        )

        self.assertFalse(entry["profile_admitted"])

        self.register(self.result)

        self.assertEqual(
            registry_summary(self.path)["admitted_profiles"],
            0,
        )

    def test_read_only_registry(self):
        self.register(self.result)

        original = self.path.read_bytes()

        registry_summary(self.path)

        self.assertEqual(
            self.path.read_bytes(),
            original,
        )


if __name__ == "__main__":
    unittest.main()
