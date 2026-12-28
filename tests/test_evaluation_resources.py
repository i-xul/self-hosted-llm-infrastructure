"""Tests for unified evaluation resource integration."""

import tempfile
import unittest

from pathlib import Path
from unittest.mock import patch

from workbench.evaluation_resources import (
    check_evaluation_resources,
    calibrate_evaluation_model,
    PRIMARY_MODEL,
)


MODULE = "workbench.evaluation_resources"


class EvaluationResourceTests(unittest.TestCase):

    def check(self, model, diagnostic, benchmark):
        with patch(
            MODULE + ".verify_local_metadata",
            return_value={"model": model},
        ), patch(
            MODULE + ".read_registry",
            return_value=[],
        ), patch(
            MODULE + ".read_snapshot",
        ), patch(
            MODULE + ".evaluate_measured_admission",
            side_effect=[diagnostic, benchmark],
        ), patch(
            MODULE + ".evaluate_calibration_admission",
            return_value={"admitted": True},
        ), patch(
            MODULE + ".run_calibration",
        ) as calibrate:

            result = check_evaluation_resources(
                {},
                "registry.sqlite3",
                model,
            )

            calibrate.assert_not_called()

            return result

    def test_primary_benchmark_ready(self):
        decision = {
            "existing_profile_admitted": True,
        }

        result = self.check(
            PRIMARY_MODEL,
            decision,
            decision,
        )

        self.assertTrue(result["benchmark_ready"])
        self.assertFalse(result["generation_authorized"])

    def test_primary_resource_blocked(self):
        decision = {
            "existing_profile_admitted": False,
        }

        result = self.check(
            PRIMARY_MODEL,
            decision,
            decision,
        )

        self.assertFalse(result["benchmark_ready"])

    def test_measured_diagnostic_not_benchmark_admitted(self):
        result = self.check(
            "example:8b",
            {
                "would_admit_diagnostic": True,
            },
            {
                "status": "blocked",
            },
        )

        self.assertFalse(result["benchmark_ready"])
        self.assertFalse(result["benchmark_engine_supported"])

    def test_review_required_profile_not_promoted(self):
        result = self.check(
            "example:8b",
            {
                "status": "blocked",
                "would_admit_diagnostic": False,
            },
            {
                "status": "blocked",
            },
        )

        self.assertFalse(result["benchmark_ready"])
        self.assertFalse(result["generation_authorized"])
        self.assertEqual(result["generation_requests"], 0)

    @patch(MODULE + ".run_calibration")
    def test_existing_output_rejected(self, calibrate):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "existing.json"
            output.write_text("original", encoding="utf-8")

            with self.assertRaises(FileExistsError):
                calibrate_evaluation_model(
                    {},
                    "registry.sqlite3",
                    "example:8b",
                    output,
                )

            self.assertEqual(
                output.read_text(encoding="utf-8"),
                "original",
            )

        calibrate.assert_not_called()

    @patch(MODULE + ".run_calibration")
    @patch(MODULE + ".read_snapshot")
    @patch(MODULE + ".verify_local_metadata")
    def test_competing_model_blocks_calibration(
        self,
        identity,
        snapshot,
        calibrate,
    ):
        snapshot.return_value.active_models = ["other:8b"]

        with tempfile.TemporaryDirectory() as directory:
            with self.assertRaises(RuntimeError):
                calibrate_evaluation_model(
                    {},
                    "registry.sqlite3",
                    "example:8b",
                    Path(directory) / "result.json",
                )

        calibrate.assert_not_called()

    @patch(MODULE + ".register_calibrations")
    @patch(MODULE + ".validate_evidence")
    @patch(MODULE + ".run_calibration")
    @patch(MODULE + ".read_snapshot")
    @patch(MODULE + ".verify_local_metadata")
    def test_explicit_calibration_registered(
        self,
        identity,
        snapshot,
        calibrate,
        evidence,
        register,
    ):
        snapshot.return_value.active_models = []

        calibrate.return_value = {
            "status": "measurement_completed",
        }

        evidence.return_value = {
            "run_id": "test-run",
        }

        register.return_value = {
            "inserted": 1,
            "duplicates": 0,
        }

        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "calibration.json"

            result = calibrate_evaluation_model(
                {},
                "registry.sqlite3",
                "example:8b",
                output,
            )

            self.assertTrue(output.is_file())
            self.assertFalse(result["production_profile_admitted"])
            self.assertFalse(result["benchmark_execution_started"])

        calibrate.assert_called_once_with(
            {},
            "example:8b",
            4096,
            bootstrap=True,
        )

        register.assert_called_once()


if __name__ == "__main__":
    unittest.main()
