"""Controlled resource calibration tests."""

import hashlib
import json
import threading
import unittest

from unittest.mock import Mock

from workbench.model_calibration import (
    run_calibration,
    run_sampled,
    snapshot_record,
    summarize_measurements,
)

from workbench.repository_model_profiles import PRIMARY_MODEL

from workbench.resource_admission import ResourceSnapshot


class ModelCalibrationTests(unittest.TestCase):

    def setUp(self):
        self.model = PRIMARY_MODEL

        self.identity = {
            "model": self.model,
            "digest": "a" * 64,
            "ollama_version": "test-version",
        }

        fixture = {
            "name": self.model,
            "digest": "a" * 64,
            "context_length": 32768,
        }

        models = [fixture]

        self.metadata = {
            "models": models,
            "model_count": 1,
            "ollama_version": "test-version",
            "metadata_sha256": hashlib.sha256(
                json.dumps(
                    models,
                    sort_keys=True,
                    separators=(",", ":"),
                    ensure_ascii=True,
                ).encode("utf-8")
            ).hexdigest(),
        }

        self.baseline = ResourceSnapshot(
            free_ram_gib=20.0,
            dedicated_gpu_used_gib=2.0,
            active_models=(),
        )

        self.active = ResourceSnapshot(
            free_ram_gib=12.0,
            dedicated_gpu_used_gib=14.0,
            active_models=(self.model,),
        )

        self.reader = Mock(
            return_value=self.baseline
        )

        self.generator = Mock(return_value={
            "response": "RESOURCE_CALIBRATION_OK",
            "done": True,
            "done_reason": "stop",
            "eval_count": 4,
        })

        self.admission = Mock(return_value={
            "admitted": True,
            "reasons": [],
        })

        self.identity_reader = Mock(
            return_value=self.identity
        )

        def monitor(operation, reader, interval):
            return {
                "response": operation(),
                "error": None,
                "samples": [
                    snapshot_record(self.active)
                ],
                "sampling_errors": [],
            }

        self.monitor = monitor

    def calibrate(self):
        return run_calibration(
            self.metadata,
            self.model,
            4096,
            identity_reader=self.identity_reader,
            snapshot_reader=self.reader,
            generator=self.generator,
            admission=self.admission,
            monitor=self.monitor,
        )

    def test_completed_measurement(self):
        result = self.calibrate()

        self.assertEqual(
            result["status"],
            "measurement_completed",
        )

        self.assertTrue(result["response_correct"])
        self.assertTrue(result["model_unloaded"])

        self.generator.assert_called_once()

    def test_blocked_admission(self):
        self.admission.return_value = {
            "admitted": False,
            "reasons": ["Insufficient RAM"],
        }

        result = self.calibrate()

        self.assertEqual(result["status"], "blocked")

        self.generator.assert_not_called()

    def test_model_identity_mismatch(self):
        self.identity_reader.return_value = {
            **self.identity,
            "digest": "b" * 64,
        }

        with self.assertRaises(RuntimeError):
            self.calibrate()

        self.generator.assert_not_called()

    def test_memory_delta_calculation(self):
        result = summarize_measurements(
            [
                snapshot_record(self.baseline),
                snapshot_record(self.active),
            ],
            self.model,
        )

        self.assertEqual(
            result["observed_ram_consumption_delta_gib"],
            8.0,
        )

        self.assertEqual(
            result["observed_gpu_consumption_delta_gib"],
            12.0,
        )

        self.assertEqual(
            result["active_model_samples"], 1
        )

    def test_missing_active_samples(self):
        def monitor(operation, reader, interval):
            return {
                "response": operation(),
                "error": None,
                "samples": [],
                "sampling_errors": [],
            }

        self.monitor = monitor

        result = self.calibrate()

        self.assertEqual(
            result["status"],
            "insufficient_measurements",
        )

    def test_model_still_loaded(self):
        self.reader.side_effect = [
            self.baseline,
            self.active,
        ]

        result = self.calibrate()

        self.assertEqual(
            result["status"],
            "model_still_loaded",
        )

    def test_unknown_model_rejected(self):
        self.model = "not-calibrated"

        with self.assertRaises(ValueError):
            self.calibrate()

        self.generator.assert_not_called()

    def test_no_automatic_profile_promotion(self):
        result = self.calibrate()

        self.assertFalse(
            result["eligible_for_profile_update"]
        )

        self.assertEqual(result["cloud_api_requests"], 0)

    def test_incorrect_response_rejected(self):
        self.generator.return_value["response"] = "Incorrect"

        result = self.calibrate()

        self.assertEqual(
            result["status"],
            "unexpected_response",
        )

    def test_sampling_thread(self):
        sampled = threading.Event()

        def reader():
            sampled.set()
            return self.active

        def operation():
            if not sampled.wait(timeout=2):
                raise RuntimeError("Sampler did not run.")

            return {"done": True}

        result = run_sampled(
            operation,
            reader,
            0.01,
        )

        self.assertIsNone(result["error"])
        self.assertTrue(result["samples"])
        self.assertEqual(result["sampling_errors"], [])


if __name__ == "__main__":
    unittest.main()
