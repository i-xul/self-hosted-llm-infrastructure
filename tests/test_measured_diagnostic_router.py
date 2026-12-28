"""Tests for opt-in measured diagnostic routing."""

import unittest

from pathlib import Path
from unittest.mock import patch

from workbench.measured_diagnostic_router import (
    select_diagnostic_model,
    run_measured_diagnostic,
)

from workbench.resource_admission import MODEL_ESTIMATES


MODULE = "workbench.measured_diagnostic_router"


class MeasuredDiagnosticRouterTests(unittest.TestCase):

    def setUp(self):
        self.registry = Path("test-registry.sqlite3")

    @patch(MODULE + ".run_calibration")
    @patch(MODULE + ".select_diagnostic_model")
    def test_dry_run_never_executes(self, select, calibrate):
        select.return_value = {
            "selected_model": "example:8b",
            "status": "selected",
        }

        result = run_measured_diagnostic(
            {},
            self.registry,
            ["example:8b"],
        )

        self.assertFalse(result["execution_started"])
        calibrate.assert_not_called()

    @patch(MODULE + ".run_calibration")
    @patch(MODULE + ".select_diagnostic_model")
    def test_explicit_execution_preserves_gate(self, select, calibrate):
        select.return_value = {
            "selected_model": "example:8b",
            "status": "selected",
        }

        calibrate.return_value = {
            "status": "measurement_completed",
        }

        result = run_measured_diagnostic(
            {},
            self.registry,
            ["example:8b"],
            execute=True,
        )

        self.assertTrue(result["execution_started"])
        self.assertFalse(result["production_profile_admitted"])

        calibrate.assert_called_once_with(
            {},
            "example:8b",
            4096,
            bootstrap=True,
            measured_registry=self.registry,
        )

    @patch(MODULE + ".run_calibration")
    @patch(MODULE + ".select_diagnostic_model")
    def test_no_candidate_never_executes(self, select, calibrate):
        select.return_value = {
            "selected_model": None,
            "status": "no_eligible_model",
        }

        result = run_measured_diagnostic(
            {},
            self.registry,
            ["example:8b"],
            execute=True,
        )

        self.assertFalse(result["execution_started"])
        calibrate.assert_not_called()

    @patch(MODULE + ".evaluate_measured_admission")
    @patch(MODULE + ".local_identity")
    @patch(MODULE + ".read_snapshot")
    @patch(MODULE + ".read_registry")
    def test_fallback_to_eligible_model(
        self,
        registry,
        snapshot,
        identity,
        evaluate,
    ):
        registry.return_value = []

        evaluate.side_effect = [
            {
                "status": "blocked",
                "would_admit_diagnostic": False,
            },
            {
                "status": "diagnostic_candidate",
                "would_admit_diagnostic": True,
            },
        ]

        result = select_diagnostic_model(
            {},
            self.registry,
            ["first:8b", "second:8b"],
        )

        self.assertEqual(
            result["selected_model"],
            "second:8b",
        )

        self.assertEqual(len(result["decisions"]), 2)

    @patch(MODULE + ".evaluate_measured_admission")
    @patch(MODULE + ".read_snapshot")
    @patch(MODULE + ".read_registry")
    def test_existing_profiles_not_selected(
        self,
        registry,
        snapshot,
        evaluate,
    ):
        model = next(iter(MODEL_ESTIMATES))

        result = select_diagnostic_model(
            {},
            self.registry,
            [model],
        )

        self.assertIsNone(result["selected_model"])
        evaluate.assert_not_called()

    def test_duplicate_models_rejected(self):
        with self.assertRaises(ValueError):
            select_diagnostic_model(
                {},
                self.registry,
                ["example:8b", "example:8b"],
            )

    def test_non_boolean_execution_rejected(self):
        with self.assertRaises(ValueError):
            run_measured_diagnostic(
                {},
                self.registry,
                ["example:8b"],
                execute="yes",
            )


if __name__ == "__main__":
    unittest.main()
